# jq

jq is a lightweight and flexible command-line JSON processor.

## Pipeline

jq parses a UTF-8 JSON stream from stdin, compiles filter expressions into bytecode, evaluates them in a portable C virtual machine with zero runtime dependencies, and prints pretty or raw output.

## Filters

- `.foo.bar` - Extract nested key (null if absent)
- `.[] | select(.ok)` - Iterate elements and keep matching items
- `map({id, name})` - Reshape every object in an array
- `group_by(.type)` - Partition an array by key value
- `@tsv / @csv` - Emit tab- or comma-separated rows with `-r`

## Quick Start

```sh
echo '[{"name":"api","ok":true},{"name":"worker","ok":false}]' | jq -r '.[] | select(.ok) | .name'
jq -c '{count: length, names: map(.name)}' services.json
```

Official manual: https://jqlang.org/manual/
