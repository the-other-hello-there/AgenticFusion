"""Scope native CLI usage without estimating tokens, costs or account quotas."""
from copy import deepcopy


COUNTERS = ('input_tokens', 'cached_input_tokens', 'cache_write_input_tokens',
            'output_tokens', 'reasoning_output_tokens')


def valid_count(value):
    return type(value) is int and value >= 0


class UsageMeter:
    """One ledger per driver; only witnessed native session boundaries count.

    Codex turn.completed counters accumulate across exec resume invocations.
    Missing boundaries and counter resets cannot be reconstructed from the next
    endpoint. Anchor that endpoint for recovery, but leave the interval unknown.
    """

    def __init__(self):
        self.endpoints = {}

    def codex(self, raw, requested_session, observed_sessions, completed=True):
        raw = deepcopy(raw)
        identities = set(value for value in observed_sessions if isinstance(value, str) and value.strip())
        identity_valid = (len(identities) == 1 and bool(observed_sessions) and
                          all(isinstance(value, str) and value.strip() for value in observed_sessions))
        session = next(iter(identities)) if identity_valid else None
        previous = self.endpoints.get(session)
        fresh = identity_valid and requested_session is None and session not in self.endpoints
        reason = None
        if not completed:
            reason = 'invocation_failed'
        elif not identity_valid:
            reason = 'missing_or_ambiguous_session'
        elif requested_session is not None and requested_session != session:
            reason = 'session_changed'
        elif requested_session is None and not fresh:
            reason = 'fresh_session_reused'
        elif not fresh and previous is None:
            reason = 'baseline_unknown'
        if not isinstance(raw, dict):
            reason = reason or 'usage_missing_or_malformed'

        counters = list(COUNTERS)
        if any(isinstance(value, dict) and 'total_tokens' in value for value in (raw, previous)):
            counters.append('total_tokens')
        current = {key: raw[key] for key in counters if isinstance(raw, dict) and valid_count(raw.get(key))}
        baseline = {key: 0 for key in current} if fresh else (previous or {})
        # A decrease signals a reset/discontinuity for the whole interval. Do
        # not clamp it to zero or attribute the new cumulative total to a task.
        if not reason and any(current[key] < baseline[key] for key in current if key in baseline):
            reason = 'counter_reset'
        reasons = {}
        usage = {}
        for key in counters:
            field_reason = reason
            if not field_reason and key not in current:
                field_reason = 'counter_missing_or_invalid'
            if not field_reason and key not in baseline:
                field_reason = 'counter_baseline_unknown'
            usage[key] = None if field_reason else current[key] - baseline[key]
            if field_reason:
                reasons[key] = field_reason

        if completed and identity_valid:
            self.endpoints[session] = current if isinstance(raw, dict) else None
            if requested_session and requested_session != session:
                self.endpoints[requested_session] = None
        else:
            affected = identities | ({requested_session} if requested_session else set())
            if not identity_valid:
                affected.update(self.endpoints)
            for identity in affected:
                self.endpoints[identity] = None
        known = sum(value is not None for value in usage.values())
        return {'usage': usage, 'usage_raw': raw, 'usage_accounting': {
            'source': 'codex.turn.completed', 'native_scope': 'thread_cumulative',
            'scope': 'invocation', 'session': session, 'requested_session': requested_session,
            'baseline': deepcopy(baseline), 'fresh_session': fresh,
            'status': 'known' if not reasons else ('partial' if known else 'unknown'),
            'unknown_reasons': reasons}}

    @staticmethod
    def claude(raw, completed=True):
        # Claude's result payload has a different protocol. Preserve it as
        # reported; never apply Codex thread subtraction or invent a cost.
        return {'usage': deepcopy(raw) if completed and isinstance(raw, dict) else {},
                'usage_raw': deepcopy(raw), 'usage_accounting': {
                    'source': 'claude.result', 'native_scope': 'cli_result',
                    'scope': 'cli_result', 'status': 'reported' if completed and isinstance(raw, dict) else 'unknown'}}
