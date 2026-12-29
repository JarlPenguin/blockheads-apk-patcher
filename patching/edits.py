"""Checked changes to the decoded tree after the selected upstream hunks."""
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Edit:
    target: str
    before: Path
    after: Path


@dataclass(frozen=True)
class Resource:
    target: str
    source: Path


def validate(modules):
    copies, targets = set(), set()
    for module in modules:
        for change in (*module.edits, *module.resources):
            target = change.target
            if not re.fullmatch(r'(?:AndroidManifest\.xml|res/[\w.-]+/[\w.-]+|smali(?:_classes\d+)?/[\w/$-]+\.smali)', target):
                raise ValueError(f'Unsupported decoded path: {target}')
            if '..' in Path(target).parts:
                raise ValueError(f'Invalid decoded path: {target}')
            if isinstance(change, Resource):
                if not target.startswith('res/') or target in targets:
                    raise ValueError(f'Invalid or duplicate resource: {target}')
                copies.add(target)
            elif target in copies or not change.before.read_bytes():
                raise ValueError(f'Conflicting or empty edit: {target}')
            targets.add(target)


def check_content(target, data):
    if target.endswith('.xml'):
        try:
            root = ET.fromstring(data)
        except ET.ParseError as exc:
            raise ValueError(f'{target}: {exc}') from exc
        if root.tag == 'resources':
            seen = set()
            for item in root:
                key = (item.get('type', item.tag), item.get('name'))
                if key[1] and key in seen:
                    raise ValueError(f'{target}: duplicate resource {key}')
                seen.add(key)
    if target.endswith('.smali'):
        methods = set()
        for body in re.split(rb'(?m)^\.method ', data)[1:]:
            signature = body.splitlines()[0].split()[-1]
            # A packed switch contains bare references to labels defined above it.
            body = re.sub(rb'(?ms)^[ \t]*\.packed-switch\b.*?^[ \t]*\.end packed-switch\b', b'', body)
            labels = re.findall(rb'(?m)^[ \t]*:([\w$.-]+)[ \t]*$', body)
            if signature in methods or len(set(labels)) != len(labels):
                raise ValueError(f'{target}: duplicate method or label in {signature!r}')
            methods.add(signature)


def apply(tree, modules):
    """Locate all edits against the same intermediate. Never match another edit's output."""
    validate(modules)
    edits = defaultdict(list)
    pending = {}
    for module in modules:
        for copy in module.resources:
            if (tree / copy.target).exists():
                raise ValueError(f'Resource already exists: {copy.target}')
            pending[copy.target] = copy.source.read_bytes()
        for edit in module.edits:
            edits[edit.target].append(edit)
    for target, changes in edits.items():
        data = (tree / target).read_bytes()
        spans = []
        for edit in changes:
            anchor = edit.before.read_bytes()
            pos = data.find(anchor)
            if pos < 0 or data.find(anchor, pos + 1) >= 0:
                raise ValueError(f'{target}: missing or ambiguous context for {edit.before.name}')
            spans.append((pos, pos + len(anchor), edit.after.read_bytes()))
        limit = len(data)
        for start, end, replacement in sorted(spans, reverse=True):
            if end > limit:
                raise ValueError(f'{target}: overlapping edits')
            data = data[:start] + replacement + data[end:]
            limit = start
        pending[target] = data
    for target, data in pending.items():
        check_content(target, data)
    for target, data in pending.items():
        path = tree / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
