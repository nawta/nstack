from time import perf_counter
from unique import unique_items


def reference(values):
    output = []
    for value in values:
        if value not in output:
            output.append(value)
    return output


values = list(range(3500))
def measure(fn):
    samples = []
    for _ in range(3):
        start = perf_counter()
        result = fn(values)
        elapsed = perf_counter() - start
        assert result == values
        samples.append(elapsed)
    return min(samples)

baseline = measure(reference)
candidate = measure(unique_items)
ratio = baseline / candidate
print(f"speedup: {ratio:.2f}x")
if ratio < 5:
    raise SystemExit(1)
