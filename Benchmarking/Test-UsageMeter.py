"""Independent usage oracles, fault boundaries and preserved real-run replay."""
import hashlib
import json
from pathlib import Path
import unittest

from usage_meter import COUNTERS, UsageMeter

ROOT = Path(__file__).resolve().parents[1]


def counts(input_tokens, output_tokens=3):
    return dict(input_tokens=input_tokens, output_tokens=output_tokens,
                cached_input_tokens=0, cache_write_input_tokens=0, reasoning_output_tokens=0)


class UsageTests(unittest.TestCase):
    def test_preparation_resume_and_fresh_session_are_separate_intervals(self):
        meter = UsageMeter()
        prep = meter.codex(counts(20, 2), None, ['a'])
        task = meter.codex(counts(35, 6), 'a', ['a', 'a'])
        fresh = meter.codex(counts(8, 1), None, ['b'])
        again = meter.codex(counts(40, 9), 'a', ['a'])
        self.assertEqual([value['usage']['input_tokens'] for value in (prep, task, fresh, again)], [20, 15, 8, 5])
        self.assertEqual(task['usage']['output_tokens'], 4)
        self.assertEqual(task['usage_accounting']['baseline'], counts(20, 2))
        self.assertEqual(task['usage_raw'], counts(35, 6))

    def test_reset_is_unknown_then_recovers_from_new_endpoint(self):
        meter = UsageMeter()
        meter.codex(counts(100, 20), None, ['a'])
        reset = meter.codex(counts(10, 2), 'a', ['a'])
        self.assertTrue(all(value is None for value in reset['usage'].values()))
        self.assertEqual(set(reset['usage_accounting']['unknown_reasons'].values()), {'counter_reset'})
        self.assertEqual(meter.codex(counts(14, 5), 'a', ['a'])['usage'], counts(4, 3))

    def test_unknown_resume_is_anchored_without_charging_old_history(self):
        meter = UsageMeter()
        one = meter.codex(counts(100), 'external', ['external'])
        two = meter.codex(counts(130, 7), 'external', ['external'])
        self.assertIsNone(one['usage']['input_tokens'])
        self.assertEqual(two['usage']['input_tokens'], 30)

    def test_missing_usage_breaks_boundary_instead_of_becoming_zero(self):
        for missing in (None, [], 'bad'):
            with self.subTest(missing=missing):
                meter = UsageMeter()
                meter.codex(counts(20), None, ['a'])
                self.assertIsNone(meter.codex(missing, 'a', ['a'])['usage']['input_tokens'])
                self.assertIsNone(meter.codex(counts(80), 'a', ['a'])['usage']['input_tokens'])
                self.assertEqual(meter.codex(counts(90), 'a', ['a'])['usage']['input_tokens'], 10)

    def test_invalid_counter_and_its_next_baseline_remain_unknown(self):
        for invalid in (-1, True, '5', 1.5, None):
            with self.subTest(invalid=invalid):
                meter = UsageMeter()
                raw = counts(20); raw['input_tokens'] = invalid
                self.assertIsNone(meter.codex(raw, None, ['a'])['usage']['input_tokens'])
                self.assertIsNone(meter.codex(counts(80, 6), 'a', ['a'])['usage']['input_tokens'])
                self.assertEqual(meter.codex(counts(90, 9), 'a', ['a'])['usage']['input_tokens'], 10)

    def test_optional_fields_need_a_witnessed_start_and_end(self):
        meter = UsageMeter()
        one = meter.codex({'input_tokens': 0, 'output_tokens': 0}, None, ['a'])
        self.assertEqual(one['usage']['input_tokens'], 0)
        self.assertIsNone(one['usage']['cached_input_tokens'])
        two = meter.codex(dict(input_tokens=30, output_tokens=9, cached_input_tokens=20), 'a', ['a'])
        self.assertIsNone(two['usage']['cached_input_tokens'])
        three = meter.codex(dict(input_tokens=50, output_tokens=12, cached_input_tokens=29), 'a', ['a'])
        self.assertEqual(three['usage']['cached_input_tokens'], 9)
        meter.codex(dict(input_tokens=55, output_tokens=15), 'a', ['a'])
        self.assertIsNone(meter.codex(dict(input_tokens=60, output_tokens=18, cached_input_tokens=35), 'a', ['a'])['usage']['cached_input_tokens'])

    def test_failure_does_not_charge_unobserved_work_to_next_task(self):
        meter = UsageMeter()
        meter.codex(counts(20), None, ['a'])
        failed = meter.codex(counts(40), 'a', ['a'], completed=False)
        self.assertEqual(failed['usage_raw'], counts(40))
        self.assertIsNone(failed['usage']['input_tokens'])
        self.assertIsNone(meter.codex(counts(80), 'a', ['a'])['usage']['input_tokens'])
        self.assertEqual(meter.codex(counts(90), 'a', ['a'])['usage']['input_tokens'], 10)

    def test_missing_ambiguous_or_changed_identity_cannot_cross_charge_sessions(self):
        for observed in ([], ['a', 'b'], ['a', None], [42], ['b']):
            with self.subTest(observed=observed):
                meter = UsageMeter()
                meter.codex(counts(20), None, ['a'])
                bad = meter.codex(counts(50), 'a', observed)
                self.assertIsNone(bad['usage']['input_tokens'])
                self.assertIsNone(meter.codex(counts(80), 'a', ['a'])['usage']['input_tokens'])

    def test_fresh_request_that_reuses_session_is_not_treated_as_zero(self):
        meter = UsageMeter()
        meter.codex(counts(20), None, ['a'])
        reused = meter.codex(counts(50), None, ['a'])
        self.assertIsNone(reused['usage']['input_tokens'])
        self.assertEqual(meter.codex(counts(80), 'a', ['a'])['usage']['input_tokens'], 30)

    def test_raw_payload_and_returned_metadata_cannot_mutate_ledger(self):
        meter = UsageMeter(); raw = counts(20)
        result = meter.codex(raw, None, ['a'])
        raw['input_tokens'] = 1000
        result['usage_raw']['input_tokens'] = 2000
        result['usage_accounting']['baseline']['input_tokens'] = 3000
        self.assertEqual(meter.codex(counts(30), 'a', ['a'])['usage']['input_tokens'], 10)

    def test_claude_native_result_is_preserved_including_cost(self):
        raw = {'input_tokens': 11, 'cache_read_input_tokens': 7, 'reported_cost_usd': .05}
        self.assertEqual(UsageMeter.claude(raw)['usage'], raw)
        self.assertEqual(UsageMeter.claude(raw)['usage_raw'], raw)
        self.assertEqual(UsageMeter.claude(raw)['usage_accounting']['native_scope'], 'cli_result')
        self.assertEqual(UsageMeter.claude(raw, completed=False)['usage'], {})

    def test_preserved_native_run_matches_independent_task_and_session_totals(self):
        directory = ROOT / 'Benchmarking/Results/aca7a49cd9fa460c9465791091b694d2'
        report_path = directory / 'report.json'
        report_bytes = report_path.read_bytes()
        self.assertEqual(hashlib.sha256(report_bytes).hexdigest(), '7797ca1890ea94212aa3115786b4177dcece565d082f1901de7606b3058bc4ab')
        report = json.loads(report_bytes)
        # Independent expected task results from witnessed session endpoints;
        # cached/reasoning are subsets, never added again to input/output.
        expected = [(134231,109568,827,114), (936817,908160,10268,1179),
                    (218721,212352,1047,59), (76009,75136,452,153),
                    (420700,411392,4262,186), (488540,475776,2275,422),
                    (135872,115072,1339,93)]
        meter = UsageMeter(); previous = None; replay = []
        for task, oracle in zip(report['tasks'][:7], expected):
            execution = task['execution']; session = execution['session']
            # Bind the reported counters to the preserved actual CLI events.
            event_files = []
            for name in report['artifacts']:
                if not name.endswith('/events.jsonl'):
                    continue
                events = [json.loads(line) for line in (directory / name).read_text().splitlines()]
                if any(event.get('type') == 'thread.started' and event.get('thread_id') == session for event in events):
                    totals = [event.get('usage') for event in events if event.get('type') == 'turn.completed']
                    if totals and totals[-1] == execution['usage']:
                        self.assertEqual(hashlib.sha256((directory / name).read_bytes()).hexdigest(), report['artifacts'][name])
                        event_files.append(name)
            self.assertEqual(len(event_files), 1)
            result = meter.codex(execution['usage'], previous if session == previous else None, [session])
            self.assertEqual(result['usage'], dict(zip(COUNTERS, [oracle[0], oracle[1], 0, oracle[2], oracle[3]])))
            replay.append(dict(task=task['id'], events=event_files[0], **result)); previous = session
        totals = {key: sum(item['usage'][key] for item in replay) for key in COUNTERS}
        self.assertEqual(totals, dict(input_tokens=2410890,cached_input_tokens=2307456,cache_write_input_tokens=0,output_tokens=20470,reasoning_output_tokens=2206))
        self.assertEqual(report_path.read_bytes(), report_bytes)
        evidence = {'scope': 'Current usage meter, preserved actual CLI events, independent expected deltas; no report edits, CAD or paid inference.',
                    'report_sha256': hashlib.sha256(report_bytes).hexdigest(), 'tasks': replay, 'totals': totals}
        (ROOT / '.completion-guard/task-usage-replay.json').write_text(json.dumps(evidence, indent=2) + '\n')


if __name__ == '__main__':
    unittest.main(verbosity=2)
