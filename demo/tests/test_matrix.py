import hashlib
import json
import unittest
import uuid
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from a6_scaling.client import ClientError
from a6_scaling.config import load_config
from a6_scaling.datasets import freeze_data
from a6_scaling.schemas import ClientResponse, PriceSnapshot
from a6_scaling.logging_io import read_jsonl
from a6_scaling.runner import _restore_config, reproduce_run, resume_run, run_new


ROOT = Path(__file__).resolve().parents[2]


def snapshot(directory):
    return {str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in directory.rglob('*') if path.is_file()}


class MatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('a6_scaling.client.api_key_required', side_effect=AssertionError('No key allowed')), patch(
            'socket.socket.connect', side_effect=AssertionError('No network allowed')
        ):
            cls.run_dir = run_new(ROOT / 'configs/matrix_dev.toml', f'matrix-test-{uuid.uuid4().hex[:8]}')
        cls.calls = read_jsonl(cls.run_dir / 'api_calls.jsonl')
        cls.trials = json.loads((cls.run_dir / 'trials_state.json').read_text(encoding='utf-8'))['trials']

    def test_full_grid_has_separate_candidates_and_scores(self):
        self.assertEqual(len(self.trials), 24)
        self.assertEqual(len(self.calls), 120)
        self.assertEqual(sum(call['role'] == 'solver' for call in self.calls), 72)
        self.assertEqual(sum(call['role'] == 'verifier' for call in self.calls), 48)
        self.assertEqual({row['seed'] for row in self.trials}, {17, 29})
        self.assertEqual(len({row['method'] for row in self.trials}), 6)
        used = [call_id for trial in self.trials for call_id in trial['call_ids']]
        self.assertEqual(len(used), len(set(used)))
        self.assertEqual(set(used), {call['call_id'] for call in self.calls})
        for trial in self.trials:
            self.assertEqual(trial['trial_status'], 'completed')
            self.assertEqual(len(trial['candidate_correct']), 3)
            self.assertEqual(len(trial['candidate_scores']), 0 if trial['verifier_strength'] == 'none' else 3)

    def test_actual_request_settings_and_seed_derivation_are_logged(self):
        seeds = [call['request_seed'] for call in self.calls]
        self.assertEqual(len(seeds), len(set(seeds)))
        for call in self.calls:
            parameters = call['request_parameters']
            self.assertEqual(parameters['n'], 1)
            self.assertEqual(parameters['temperature'], 0.7)
            self.assertEqual(parameters['seed'], call['request_seed'])
            self.assertFalse(call['reasoning_content_saved'])
        manifest = json.loads((self.run_dir / 'run_manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['protocol_version'], 2)
        self.assertEqual(manifest['candidate_policy'], 'independent_per_condition')

    def test_replay_is_offline_identical_and_does_not_modify_source(self):
        before = snapshot(self.run_dir)
        output = ROOT / 'demo/.tmp' / f'matrix-replay-{uuid.uuid4().hex[:8]}'
        with patch('a6_scaling.runner.build_client', side_effect=AssertionError('Replay must be offline')):
            replayed = reproduce_run(self.run_dir, output)
        original = json.loads((self.run_dir / 'metrics.json').read_text(encoding='utf-8'))
        self.assertEqual(replayed, original)
        self.assertEqual(snapshot(self.run_dir), before)
        self.assertTrue((output / 'plots/pass_at_k.png').exists())
        with self.assertRaises(FileExistsError):
            reproduce_run(self.run_dir, output)
        with self.assertRaises(FileExistsError):
            reproduce_run(self.run_dir, self.run_dir)

    def test_resume_does_not_generate_new_samples(self):
        raw = (self.run_dir / 'api_calls.jsonl').read_bytes()
        with patch('a6_scaling.runner.build_client') as build:
            resume_run(self.run_dir)
            build.return_value.complete.assert_not_called()
        self.assertEqual((self.run_dir / 'api_calls.jsonl').read_bytes(), raw)

    def test_same_seeds_reproduce_mock_text_not_response_ids(self):
        repeated = run_new(ROOT / 'configs/matrix_dev.toml', f'matrix-repeat-{uuid.uuid4().hex[:8]}')
        calls = read_jsonl(repeated / 'api_calls.jsonl')
        first = {call['request_seed']: call['visible_response_text'] for call in self.calls}
        second = {call['request_seed']: call['visible_response_text'] for call in calls}
        self.assertEqual(first, second)
        self.assertTrue({call['response_id'] for call in self.calls}.isdisjoint(call['response_id'] for call in calls))

    def test_manifest_can_relocate_and_retain_v1_templates(self):
        manifest = json.loads((self.run_dir / 'run_manifest.json').read_text(encoding='utf-8'))
        effective = manifest['effective_config_without_secrets']
        previous_root = Path('Z:/old-location')
        effective['paths'] = {
            'project_root': str(previous_root),
            'question_file': str(previous_root / effective['dataset']['question_file']),
            'answer_file': str(previous_root / effective['dataset']['answer_file']),
            'price_snapshot': str(previous_root / effective['budget']['price_snapshot']),
            'output_root': str(previous_root / effective['run']['output_root']),
        }
        manifest['config_sha256'] = hashlib.sha256(json.dumps(effective, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        manifest['prompt_versions_and_sha256'] = {key: value for key, value in manifest['prompt_versions_and_sha256'].items() if key.endswith('_v1')}
        restored = _restore_config(manifest)
        self.assertEqual(restored.root, ROOT)
        self.assertTrue(restored.question_file.exists())


class MatrixConfigTests(unittest.TestCase):
    def config_file(self, text):
        path = ROOT / 'demo/.tmp' / f'matrix-config-{uuid.uuid4().hex[:8]}.toml'
        path.write_text(text, encoding='utf-8')
        self.addCleanup(path.unlink)
        return path

    def test_unsupported_or_repeated_seeds_are_rejected(self):
        text = (ROOT / 'configs/matrix_dev.toml').read_text(encoding='utf-8')
        for old, new in [('seed_supported = true', 'seed_supported = false'), ('seeds = [17, 29]', 'seeds = [17, 17]')]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                load_config(self.config_file(text.replace(old, new)))

    def test_external_spend_prevents_budget_reset_without_api_calls(self):
        text = (ROOT / 'configs/dev.toml').read_text(encoding='utf-8').replace('[budget]', '[budget]\nexternal_spend_cny = "90"')
        with patch('a6_scaling.runner.build_client', side_effect=AssertionError('Budget must stop before client creation')):
            run_dir = run_new(self.config_file(text), f'budget-prior-{uuid.uuid4().hex[:8]}')
        status = json.loads((run_dir / 'status.json').read_text(encoding='utf-8'))
        self.assertEqual(status['status'], 'paused_budget')
        self.assertEqual(status['total_cost_cny'], '0.000000')
        self.assertEqual(status['project_total_cost_cny'], '90.000000')
        self.assertFalse((run_dir / 'api_calls.jsonl').exists())

    def test_failed_verifier_retains_solver_spend_and_usage(self):
        text = (ROOT / 'configs/dev.toml').read_text(encoding='utf-8')
        text = text.replace('conditions = ["direct_low", "direct_high", "self_consistency_3", "outcome_verifier", "step_verifier"]', 'conditions = ["outcome_verifier"]')
        price = PriceSnapshot('test', 'fixture', '2026-12-02', 'CNY', Decimal('2'), Decimal('0'), Decimal('8'))

        def complete(*, role, **kwargs):
            if role == 'verifier':
                raise ClientError('Explicitly rejected', http_status=400)
            return ClientResponse('FINAL_ANSWER: 42', 'stop', {'prompt_tokens': 1000000, 'completion_tokens': 1000000},
                                  'test-request', 'test-response', 'mock', 'mock')

        client = SimpleNamespace(transport='mock', complete=complete)
        with patch('a6_scaling.runner.build_client', return_value=client), patch('a6_scaling.runner.load_price_snapshot', return_value=price):
            run_dir = run_new(self.config_file(text), f'failed-cost-{uuid.uuid4().hex[:8]}')
        trial = json.loads((run_dir / 'trials_state.json').read_text(encoding='utf-8'))['trials'][0]
        self.assertEqual(trial['trial_status'], 'failed')
        self.assertEqual(trial['total_cost_cny'], '30.000000')
        self.assertEqual(trial['input_tokens'], 3000000)
        self.assertEqual(trial['output_tokens'], 3000000)
        self.assertEqual(len(trial['call_ids']), 4)
        self.assertFalse(trial['is_correct'])

    def test_prior_run_cost_is_counted_and_replay_is_not_double_billed(self):
        config = load_config(ROOT / 'configs/dev.toml')
        prior = ROOT / 'demo/.tmp' / f'prior-ledger-{uuid.uuid4().hex[:8]}'
        prior.mkdir()
        (prior / 'run_manifest.json').write_text(json.dumps({'effective_config_without_secrets': {'api': {'mock_api': True}}}), encoding='utf-8')
        (prior / 'status.json').write_text(json.dumps({'status': 'completed', 'total_cost_cny': '81', 'unknown_cost_resolved': True}), encoding='utf-8')
        from a6_scaling.runner import _prior_project_spend
        updated = replace(config, budget=dict(config.budget, prior_run_dirs=[str(prior)]))
        self.assertEqual(_prior_project_spend(updated, ROOT / 'demo/.tmp/new-run'), Decimal('81'))
        (prior / 'replay_provenance.json').write_text('{}', encoding='utf-8')
        self.assertEqual(_prior_project_spend(updated, ROOT / 'demo/.tmp/new-run'), Decimal('0'))

    def test_freeze_writes_a_separate_manifest_without_changing_old_inputs(self):
        config = load_config(ROOT / 'configs/dev.toml')
        folder = ROOT / 'demo/.tmp' / f'frozen-set-{uuid.uuid4().hex[:8]}'
        frozen = replace(config, dataset=dict(config.dataset,
                         question_file=str(folder / 'questions.jsonl'), answer_file=str(folder / 'answers.jsonl')))
        old_manifest = (ROOT / 'data/frozen/dataset_manifest.json').read_bytes()
        manifest = freeze_data(frozen, config.question_file, config.answer_file)
        self.assertEqual(manifest, folder / 'questions_manifest.json')
        self.assertEqual((ROOT / 'data/frozen/dataset_manifest.json').read_bytes(), old_manifest)
        original = frozen.question_file.read_bytes()
        with self.assertRaises(FileExistsError):
            freeze_data(frozen, config.answer_file, config.question_file)
        self.assertEqual(frozen.question_file.read_bytes(), original)

    def test_paid_mode_cannot_use_zero_cost_mock_pricing(self):
        text = (ROOT / 'configs/dev.toml').read_text(encoding='utf-8').replace('mock_api = true', 'mock_api = false')
        with self.assertRaisesRegex(ValueError, 'mock price'):
            load_config(self.config_file(text))

    def test_real_capability_claim_requires_evidence(self):
        text = (ROOT / 'configs/matrix_dev.toml').read_text(encoding='utf-8')
        text = text.replace('mock_api = true', 'mock_api = false')
        text = '\n'.join(line for line in text.splitlines() if not line.startswith('sampling_capability_source'))
        with self.assertRaisesRegex(ValueError, 'sampling_capability_source'):
            load_config(self.config_file(text))

    def test_shared_candidate_pool_cuts_solver_calls_and_replays_cleanly(self):
        text = (ROOT / 'configs/matrix_dev.toml').read_text(encoding='utf-8')
        text = text.replace('[matrix]', '[matrix]\nshare_candidates_across_verifiers = true')
        with patch('a6_scaling.client.api_key_required', side_effect=AssertionError('No key allowed')), patch(
            'socket.socket.connect', side_effect=AssertionError('No network allowed')
        ):
            run_dir = run_new(self.config_file(text), f'matrix-shared-{uuid.uuid4().hex[:8]}')
        calls = read_jsonl(run_dir / 'api_calls.jsonl')
        trials = json.loads((run_dir / 'trials_state.json').read_text(encoding='utf-8'))['trials']
        self.assertEqual(len(trials), 24)
        self.assertEqual(sum(call['role'] == 'solver' for call in calls), 24)
        self.assertEqual(sum(call['role'] == 'verifier' for call in calls), 48)
        manifest = json.loads((run_dir / 'run_manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['candidate_policy'], 'shared_per_effort_seed')
        output = ROOT / 'demo/.tmp' / f'matrix-shared-replay-{uuid.uuid4().hex[:8]}'
        replayed = reproduce_run(run_dir, output)
        original = json.loads((run_dir / 'metrics.json').read_text(encoding='utf-8'))
        self.assertEqual(replayed, original)

    def test_unseeded_matrix_and_none_effort_disable_thinking(self):
        from a6_scaling.client import request_parameters
        text = (ROOT / 'configs/matrix_dev.toml').read_text(encoding='utf-8')
        text = text.replace('seed_supported = true', 'seed_supported = false')
        text = text.replace('solver_efforts = ["low", "high"]', 'solver_efforts = ["none", "low"]')
        text = text.replace('verifier_effort = "high"', 'verifier_effort = "none"')
        text = '\n'.join(line for line in text.splitlines() if not line.startswith('seeds ='))
        config = load_config(self.config_file(text))
        params = request_parameters(config, 'none', None)
        self.assertEqual(params['extra_body'], {'thinking': {'type': 'disabled'}})
        self.assertNotIn('reasoning_effort', params)
        with patch('a6_scaling.client.api_key_required', side_effect=AssertionError('No key allowed')), patch(
            'socket.socket.connect', side_effect=AssertionError('No network allowed')
        ):
            run_dir = run_new(self.config_file(text), f'matrix-unseeded-{uuid.uuid4().hex[:8]}')
        status = json.loads((run_dir / 'status.json').read_text(encoding='utf-8'))
        self.assertEqual(status['status'], 'completed')


if __name__ == '__main__':
    unittest.main()
