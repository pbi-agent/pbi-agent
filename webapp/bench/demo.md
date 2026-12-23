## Why the sales report is slow

The slow part is the **year-over-year measure**, not the data model. It scans the whole `Sales` table for *every* visual, as [the storage engine docs](https://example.com/storage-engine) explain. Rewriting it costs about $5 of capacity and saves far more.

### 1. Measure the baseline

```bash
uv run python profile_report.py --report sales
```

Prose after a closed code block is **still formatted while it streams**, so you never see stray `**` markers here.

### 2. Rewrite the query

```python
from dataclasses import dataclass


@dataclass
class Timing:
    """One visual's query time in milliseconds."""

    visual: str
    before: float
    after: float

    @property
    def speedup(self) -> float:
        return self.before / self.after


def slowest(timings: list[Timing], limit: int = 3) -> list[Timing]:
    # Highest cost first, so the report shows what matters
    return sorted(timings, key=lambda t: t.before, reverse=True)[:limit]
```

### 3. Compare the results

| Visual | Before (ms) | After (ms) | Speedup |
| --- | --- | --- | --- |
| Revenue by region | 2400 | 300 | 8x |
| Year over year | 1800 | 240 | 7.5x |
| Top customers, all time | 950 | 190 | 5x |

The speedup $$S = \frac{t_{before}}{t_{after}}$$ is limited by the share $$p$$ of work that got faster:

$$
S_{total} = \frac{1}{(1 - p) + \frac{p}{S}}
$$

### 4. How a refresh runs now

```mermaid
flowchart LR
  A[Refresh] --> B{Cached?}
  B -->|Yes| C[Return result]
  B -->|No| D[Scan one year]
  D --> E[Store in cache]
  E --> C
```

That is **all three visuals** under 300 ms.

### 5. Results at a glance

```visual
{"columns":3,"fields":[{"kind":"kpi","label":"Slowest visual","value":"300 ms","trend":-87.5,"good_trend":"down"},{"kind":"kpi","label":"Cache hit rate","value":"92%","trend":14,"good_trend":"up"},{"kind":"metric","label":"Visuals checked","value":3}]}
```

These blocks are **display only** and keep their state while text streams below them.

```visual
{"title":"Query time by visual","description":"Milliseconds, lower is better","layout":"tabs","fields":[{"kind":"bar","label":"Before and after","group":"Compare","options":["Before","After"],"rows":[["Region",2400,300],["Year over year",1800,240],["Customers",950,190]]},{"kind":"line","label":"Median per day","group":"Trend","rows":[["Mon",1720],["Tue",1690],["Wed",840],["Thu",310],["Fri",243]]},{"kind":"donut","label":"Share of remaining time","group":"Share","rows":[["Region",300],["Year over year",240],["Customers",190]]}]}
```

### 6. What changed

```visual
{"kind":"changes","label":"Measure changes","before_label":"Old","after_label":"New","items":[{"title":"Date filter","before":"All years","after":"Current and previous year","impact":"8x fewer rows","status":"improvement"},{"title":"Memory use","before":"210 MB","after":"260 MB","impact":"Cache kept in memory","status":"attention"},{"title":"Result cache","after":"15 minutes","status":"added"}]}
```

```visual
{"kind":"preview","label":"Refresh, step by step","before_label":"Before","after_label":"After","rows":[["Open report","Scan Sales\n(all years)","Check cache"],["Change filter","Scan Sales\n(all years)","Scan one year"],["Reopen","Scan again","Return cached result"]]}
```

```visual
{"title":"Rollout","layout":"accordion","fields":[{"kind":"steps","label":"Plan","group":"Plan","items":[{"title":"Profile the report","status":"done"},{"title":"Rewrite the measure","status":"done","detail":"src/measures/sales.py:42"},{"title":"Test with real users","status":"active"},{"title":"Publish","status":"pending"}]},{"kind":"progress","label":"Rollout complete","group":"Plan","value":60},{"kind":"note","label":"Risk","group":"Notes","value":"Totals older than two years now load on demand."}]}
```

```visual
{"kind":"table","label":"Follow-up tasks","headers":["Task","Owner","File"],"rows":[["Add a regression test","Data team","tests/test_sales.py"],["Document the cache","Docs","docs/cache.md"]]}
```

```visual
{"kind":"cards","label":"Next step","recommended":"cache","rows":[["cache","Extend the cache","Cover the two other reports"],["model","Split the table","Move old years to an archive"]]}
```

An invalid block falls back to its source instead of breaking the answer:

```visual
{"kind":"progress","label":"Impossible","value":140}
```

That is the **whole answer**.
