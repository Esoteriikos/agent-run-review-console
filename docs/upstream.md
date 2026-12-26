# Fixes worth sending upstream

## TRAIL: one annotation file is not valid JSON

Repository: [patronus-ai/trail-benchmark](https://github.com/patronus-ai/trail-benchmark), at `0ffbed9db859`.

`benchmarking/processed_annotations_gaia/a96c6811716c0473b86a23321db79c34.json`
has a comma after the last entry of its `errors` list, on line 38. Strict parsers
stop there:

```
json.decoder.JSONDecodeError: Illegal trailing comma before end of array: line 38 column 10
```

The fix is to remove the comma. To find such files:

```
python -c "import glob, json; [json.load(open(f, encoding='utf-8')) for f in glob.glob('benchmarking/processed_annotations_*/*.json')]"
```

`study/traces.py` removes the comma when strict parsing fails, so the results here
include this trace.
