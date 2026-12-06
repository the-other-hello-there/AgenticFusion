"""Resolve explicitly selected current-device profiles. Native inputs are read-only; snapshots stay project-local."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path

KINDS = ('machine', 'process', 'filament')
PRIVATE = ('password', 'api_key', 'apikey', 'token', 'access_code', 'print_host', 'printhost',
           'device_id', 'serial', 'ip_address', 'hostname', 'user_id', 'host_type')
SECRET_FILES = {'auth.json', 'credentials.json', '.credentials.json', 'secrets.json', 'token.json', 'tokens.json', 'providers.json', '.claude.json'}


def read_snapshot(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError('Oversized native profile/configuration.')
    text = raw.decode('utf-8-sig').lstrip()
    data, end = json.JSONDecoder().raw_decode(text)
    tail = text[end:].strip()
    if not isinstance(data, dict) or tail and not all(s.startswith('#') for s in tail.splitlines()):
        raise ValueError('Malformed native profile/configuration.')
    return data, hashlib.sha256(raw).hexdigest()


def scrub(value):
    if isinstance(value, dict):
        if value.get('post_process') not in (None, '', []):
            raise ValueError('Configured external postprocessing requires a separately reviewed job recipe.')
        return {k: scrub(v) for k, v in value.items() if not any(p in k.casefold() for p in PRIVATE)}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


class Resolver:
    def __init__(self, roots):
        """roots: (directory, priority); caller selects the current installation."""
        self.index, self.dependencies, self.warnings, self.unreadable = {}, {}, [], []
        count = 0
        for base, priority in roots:
            base = Path(base).resolve()
            if not base.is_dir():
                continue
            # Do not follow linked directories into other accounts/installations.
            def walk(folder):
                for path in sorted(folder.iterdir()):
                    if path.is_symlink() or getattr(path.lstat(), 'st_reparse_tag', 0) in (0xA0000003, 0xA000000C):
                        continue
                    if path.is_dir():
                        yield from walk(path)
                    elif path.suffix.casefold() == '.json':
                        yield path
            for path in walk(base):
                count += 1
                if count > 30000:
                    raise ValueError('Profile discovery exceeds bounds; narrow the selected roots.')
                if path.name.casefold() in SECRET_FILES or path.name.casefold().startswith('.env'):
                    continue
                parts = [base.name.casefold(), *[part.casefold() for part in path.relative_to(base).parts[:-1]]]
                kind = next((p for p in reversed(parts) if p in KINDS), None)
                if kind is None:
                    continue
                try:
                    data, digest = read_snapshot(path)
                    name = data.get('name', path.stem)
                    if not isinstance(name, str) or not name or data.get('type', kind) != kind:
                        continue
                except (OSError, ValueError, UnicodeError):
                    self.unreadable.append((kind, priority, path))
                    if len(self.warnings) < 20:
                        self.warnings.append('Unreadable profile: ' + str(path))
                    continue
                self.index.setdefault((kind, name), []).append((priority, path, digest))

    def resolve(self, kind, name):
        return scrub(self._resolve(kind, name))

    def _resolve(self, kind, name, child=None, trail=()):
        if kind not in KINDS or not isinstance(name, str) or not name:
            raise ValueError('Select an explicit current-device profile name and kind.')
        key = (kind, name)
        if key in trail or len(trail) >= 30:
            raise ValueError('Cyclic/deep profile inheritance or includes: ' + name)
        choices = self.index.get(key, [])
        highest = max((x[0] for x in choices), default=-1)
        if any(k == kind and priority > highest for k, priority, _ in self.unreadable):
            raise ValueError('Unreadable current-device override; inspect/narrow the selected roots before resolving: ' + name)
        if not choices:
            raise ValueError('Selected profile or dependency unavailable: ' + name)
        priority = max(x[0] for x in choices)
        choices = [x for x in choices if x[0] == priority]
        if child is not None and len(choices) > 1:
            # A same-vendor dependency may disambiguate duplicate system names.
            scores = [len(Path(os.path.commonpath([str(child.parent), str(x[1].parent)])).parts)
                      if child.drive.casefold() == x[1].drive.casefold() else 0 for x in choices]
            choices = [x for x, score in zip(choices, scores) if score == max(scores)]
        if len({x[2] for x in choices}) > 1:
            raise ValueError('Ambiguous native profile name; narrow current-device roots: ' + name)
        _, path, digest = choices[0]
        data, current_digest = read_snapshot(path)
        if current_digest != digest:
            raise ValueError('Profile changed during resolution; rediscover: ' + name)
        self.dependencies[str(path)] = {'path': str(path), 'sha256': digest, 'name': name, 'kind': kind}
        active = (*trail, key)
        parent = data.get('inherits')
        if parent is not None and not isinstance(parent, str):
            raise ValueError('Invalid inheritance name: ' + name)
        result = self._resolve(kind, parent, path, active) if parent else {}
        includes = data.get('include', [])
        if not isinstance(includes, list) or not all(isinstance(v, str) and v for v in includes):
            raise ValueError('Invalid profile include list: ' + name)
        for included in includes:
            result.update(self._resolve(kind, included, path, active))
        result.update({k: copy.deepcopy(v) for k, v in data.items() if k not in ('inherits', 'include')})
        return result

    def verify_sources(self):
        for entry in self.dependencies.values():
            if read_snapshot(entry['path'])[1] != entry['sha256']:
                raise ValueError('Profile dependencies changed; resolve the job again.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--system-root', type=Path, action='append', default=[])
    parser.add_argument('--user-root', type=Path, action='append', default=[])
    parser.add_argument('--machine', required=True)
    parser.add_argument('--process', required=True)
    parser.add_argument('--filament', action='append', required=True)
    parser.add_argument('--project-dir', type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args(argv)
    try:
        if not args.system_root and not args.user_root:
            raise ValueError('Supply roots from the selected current installation; no global/default root is assumed.')
        resolver = Resolver([(p, 0) for p in args.system_root] + [(p, 1) for p in args.user_root])
        machine = resolver.resolve('machine', args.machine)
        process = resolver.resolve('process', args.process)
        filaments = [resolver.resolve('filament', name) for name in args.filament]
        resolver.verify_sources()
        summary = {'schema': 1, 'purpose': 'current-job snapshot; not a transferable active profile',
                   'selected': {'machine': args.machine, 'process': args.process, 'filaments': args.filament},
                   'dependency_count': len(resolver.dependencies), 'warnings': resolver.warnings}
        if args.output_dir:
            root = args.project_dir.resolve(strict=True)
            if not (root/'Project.md').is_file() or not (root/'Agentic-Fusion.md').is_file():
                raise ValueError('Snapshot output requires an initialized project folder.')
            target = args.output_dir if args.output_dir.is_absolute() else root/args.output_dir
            relative = target.relative_to(root)
            if not relative.parts or '..' in relative.parts:
                raise ValueError('Snapshot output must be a new folder inside this project.')
            cursor = root
            for part in relative.parts:
                cursor /= part
                if cursor.is_symlink() or (cursor.exists() and getattr(cursor.lstat(), 'st_reparse_tag', 0) in (0xA0000003, 0xA000000C)):
                    raise ValueError('Snapshot output cannot traverse filesystem links.')
            if not target.resolve().is_relative_to(root):
                raise ValueError('Snapshot output escaped this project.')
            target.mkdir(parents=True, exist_ok=False)
            contents = {'machine.json': machine, 'process.json': process,
                        **{'filament-%d.json' % (i+1): data for i,data in enumerate(filaments)}}
            files = {}
            for name, data in contents.items():
                raw = (json.dumps(data, ensure_ascii=False, indent=2)+'\n').encode('utf-8')
                with (target/name).open('xb') as stream:
                    stream.write(raw)
                files[name] = hashlib.sha256(raw).hexdigest()
            resolver.verify_sources()
            manifest = dict(summary, files=files, dependencies=list(resolver.dependencies.values()))
            with (target/'manifest.json').open('x', encoding='utf-8') as stream:
                stream.write(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
            summary['output'] = relative.as_posix()
            summary['files'] = list(files)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, UnicodeError) as error:
        print(json.dumps({'error': str(error), 'action': 'Inspect the project selection and current-device roots; no fallback profile was applied.'}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
