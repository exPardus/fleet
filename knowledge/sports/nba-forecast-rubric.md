# NBA fixture forecast rubric

Version 1.0. This is a pre-game sports forecast protocol. It produces a team
pick or abstention and an ordinal confidence grade. It does not produce a
numeric win probability.

## Evidence boundary

Use only these allowlisted sports sources:

- NBA Statistics: <https://www.nba.com/stats>
- NBA schedule and games: <https://www.nba.com/schedule>
- NBA official injury report: <https://official.nba.com/nba-injury-report/>
- Basketball-Reference game logs: <https://www.basketball-reference.com>

Every observed value must carry `source_url`, `retrieved_at_utc`, the relevant
date/window, and a short feature note. Do not use search snippets, social posts,
team-fan sites, financial/market data, or any source outside this allowlist.

## Deterministic score

Score each feature for Team A minus Team B. Each value is exactly -2, -1, 0,
+1, or +2; ties and differences below the stated threshold score 0.

| Feature | +2 / +1 rule | -2 / -1 rule |
|---|---|---|
| Season net rating | Advantage >= 5 / >= 2 points per 100 possessions | Same thresholds for Team B |
| Recent net rating | Last 10 completed games advantage >= 5 / >= 2 | Same thresholds for Team B |
| Availability | More available projected minutes by >= 15% / >= 5% | Same thresholds for Team B |
| Rest | Two or more extra rest days / one extra day | Same thresholds for Team B |
| Venue | Home team | Away team |

`total_score = sum(feature_scores)`, bounded to -10..+10. Select Team A when
`total_score > 0`, Team B when `< 0`; a zero total is an abstention.

## Missing-data and timing rules

Use only completed games before the fixture's scheduled start. A recent-rating
window needs 10 completed games for both teams. If either team's season rating,
recent rating, projected availability, rest, venue, or fixture start is missing,
stale, contradictory, or sourced outside the allowlist, abstain. “Stale” means
an injury report older than 24 hours at forecast time. If a report is updated
after the forecast, invalidate the forecast and recompute. Never impute a
missing feature or silently convert it to zero.

## Coverage and confidence grade

`coverage = known_required_features / 5`. A pick is eligible only at coverage
1.0. Let `margin = abs(total_score)`.

- **A**: coverage 1.0 and margin >= 6.
- **B**: coverage 1.0 and margin 4–5.
- **C**: coverage 1.0 and margin 1–3.
- **ABSTAIN**: no eligible pick (including zero margin, missing data, stale or
  contradictory evidence).

The grade is a deterministic evidence-strength label, not a probability or
calibration claim. No numeric probability may be emitted until a held-out,
time-ordered calibration study is completed and recorded separately.

## Forecast input schema

```json
{
  "sport": "NBA",
  "fixture_id": "string",
  "scheduled_start_utc": "RFC3339 timestamp",
  "team_a": "string",
  "team_b": "string",
  "forecast_at_utc": "RFC3339 timestamp",
  "evidence": [
    {
      "feature": "season_net_rating|recent_net_rating|availability|rest|venue",
      "source_url": "allowlisted URL",
      "retrieved_at_utc": "RFC3339 timestamp",
      "window_or_date": "string",
      "value_team_a": "number|string",
      "value_team_b": "number|string",
      "note": "string"
    }
  ]
}
```

## Forecast output schema

```json
{
  "sport": "NBA",
  "fixture_id": "string",
  "forecast_at_utc": "RFC3339 timestamp",
  "pick": "team_a|team_b|abstain",
  "confidence_grade": "A|B|C|ABSTAIN",
  "feature_scores": {
    "season_net_rating": -2,
    "recent_net_rating": -2,
    "availability": -2,
    "rest": -2,
    "venue": -2
  },
  "total_score": "integer -10..10 or null",
  "coverage": "number 0..1",
  "abstain_reasons": ["string"],
  "evidence": ["source_url, retrieved_at_utc, feature note"]
}
```

Await a supervisor-selected fixture packet before filling this schema or
issuing any forecast.
