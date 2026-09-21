# MLB fixture forecast rubric

Version 1.0. This is a pre-game baseball forecast protocol. It returns a team
pick or abstention with an ordinal evidence grade; it emits no numeric
probability.

## Evidence boundary

Allow only these sports sources:

- MLB Stats: <https://www.mlb.com/stats>
- MLB schedule/game pages: <https://www.mlb.com/schedule>
- Statcast/Baseball Savant: <https://baseballsavant.mlb.com>
- Baseball-Reference (the one secondary statistics source):
  <https://www.baseball-reference.com>

Every value requires `source_url`, `retrieved_at_utc`, the applicable season or
window, and a concise feature note. Do not use sources outside this list.

## Deterministic score

Score each feature for Team A minus Team B using exactly -2, -1, 0, +1, or +2.
“Advantage” means the first team's value is better after applying the stated
direction. A tie or a difference below the lower threshold is 0.

| Feature | +2 / +1 rule | -2 / -1 rule |
|---|---|---|
| Confirmed starting pitcher | Lower Statcast xERA by >= 1.00 / >= 0.40 | Same thresholds for Team B |
| Season offense | Higher OPS+ by >= 15 / >= 7 | Same thresholds for Team B |
| Recent offense | Higher OPS over last 10 completed games by >= .080 / >= .030 | Same thresholds for Team B |
| Bullpen form | Lower ERA over last 14 days by >= 1.50 / >= 0.60, with >= 20 innings each | Same thresholds for Team B |
| Venue | Home team +1; away team -1; neutral venue 0 | Opposite sign |

`total_score = sum(feature_scores)`, bounded to -9..+9. Pick Team A for a
positive total, Team B for a negative total, and abstain at zero.

## Missing-data, freshness, and revision rules

Use only completed games before the scheduled start. Both starters need at
least three prior starts and Statcast xERA; both offenses need a complete
10-game window; both bullpens need the stated 20 innings; and the fixture,
venue, start time, and probable starters must be confirmed. A missing or
contradictory required value causes abstention; never impute or treat missing
data as zero.

The probable-starter evidence must be at most 24 hours old at forecast time.
If a starter changes, or an official MLB game page changes the scheduled start
or venue, invalidate the forecast and recompute. If no listed evidence was
retrieved within 24 hours of forecast time, abstain. A later official update
supersedes earlier evidence.

## Coverage and grade

`coverage = known_required_features / 5`. A pick is eligible only at coverage
1.0. Let `margin = abs(total_score)`.

- **A**: coverage 1.0 and margin >= 6.
- **B**: coverage 1.0 and margin 3–5.
- **C**: coverage 1.0 and margin 1–2.
- **ABSTAIN**: incomplete, stale, contradictory, or zero-margin evidence.

The grade describes evidence coverage and score separation. It is not a
probability or calibration claim. Numeric probabilities remain prohibited until
a separate held-out, time-ordered calibration study exists.

## Forecast input schema

```json
{
  "sport": "MLB",
  "fixture_id": "string",
  "scheduled_start_utc": "RFC3339 timestamp",
  "team_a": "string",
  "team_b": "string",
  "forecast_at_utc": "RFC3339 timestamp",
  "evidence": [
    {
      "feature": "starting_pitcher|season_offense|recent_offense|bullpen|venue",
      "source_url": "allowlisted URL",
      "retrieved_at_utc": "RFC3339 timestamp",
      "window_or_season": "string",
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
  "sport": "MLB",
  "fixture_id": "string",
  "forecast_at_utc": "RFC3339 timestamp",
  "pick": "team_a|team_b|abstain",
  "confidence_grade": "A|B|C|ABSTAIN",
  "feature_scores": {
    "starting_pitcher": -2,
    "season_offense": -2,
    "recent_offense": -2,
    "bullpen": -2,
    "venue": -1
  },
  "total_score": "integer -9..9 or null",
  "coverage": "number 0..1",
  "abstain_reasons": ["string"],
  "evidence": ["source_url, retrieved_at_utc, feature note"]
}
```

This addendum defines the rubric only. Do not choose a fixture or populate a
forecast until the supervisor supplies a fixture packet.
