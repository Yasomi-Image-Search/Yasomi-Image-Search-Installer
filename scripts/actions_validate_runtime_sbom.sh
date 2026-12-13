#!/bin/bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
coverage_dir=$1
python -m pip install 'jsonschema==4.25.1'
mkdir -p "$coverage_dir/schema"
for schema in bom-1.6.schema.json spdx.schema.json; do
    curl --fail --silent --show-error --max-time 60 --max-filesize 2097152 "https://cyclonedx.org/schema/$schema" -o "$coverage_dir/schema/$schema"
done
python - "$coverage_dir" <<'PY'
import hashlib, importlib.metadata, json, pathlib, sys
from jsonschema import Draft7Validator
from referencing import Registry, Resource
root = pathlib.Path(sys.argv[1])
resources = []
sources = []
for path in sorted((root / 'schema').glob('*.json')):
    raw = path.read_bytes()
    data = json.loads(raw)
    resource = Resource.from_contents(data)
    for scheme in ('http', 'https'):
        resources.append((f'{scheme}://cyclonedx.org/schema/{path.name}', resource))
    sources.append({'url': 'https://cyclonedx.org/schema/' + path.name, 'sha256': hashlib.sha256(raw).hexdigest()})
schema = json.loads((root / 'schema/bom-1.6.schema.json').read_text(encoding='utf-8'))
Draft7Validator.check_schema(schema)
validator = Draft7Validator(schema, registry=Registry().with_resources(resources))
document = json.loads((root / 'android-runtime-dependencies.cdx.json').read_text(encoding='utf-8'))
validator.validate(document)
(root / 'schema-validation.json').write_text(json.dumps({'valid': True, 'tool': 'jsonschema', 'tool_version': importlib.metadata.version('jsonschema'), 'schema_sources': sources}, indent=2), encoding='utf-8')
PY
