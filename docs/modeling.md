# Modeling

Elapsed time uses UTC instants divided by 86,400 seconds. Calendar targets are built in the owner’s time zone and saved in UTC. During an observed interval the reported velocity is the inch gain divided by elapsed days. Observed markers and interpolated lines identify distinct data quality.

The model first searches for an eligible mature cycle from the same specimen, then the same species. It retains measured anchors and uses a nondecreasing piecewise-linear reference shape. It archives constant-ratio and, for matching warocqueanum, square-hypothesis baselines when it first has sufficient inputs. The square hypothesis uses a coefficient of one per inch as an experimental scenario.

`historical_blend_v1` applies soft-L1 least squares to the reference-shaped observation residuals, scaled by 0.125 inches and square root of the noninitial observation count. It uses endpoint and duration priors with scales of two inches and five days and weights both prior residuals equally. Duration is fixed early. The final estimate blends the fitted result with the baseline prior, rounds to the product resolution, and remains at least as large as the largest observed length. No reference and emergence pair means final size is unavailable until confirmed.

The next measurement combines the duration-weighted mean of up to three recent intervals with the projected reference slope. Recent weight is 0.8 while expanding and 0.5 after 80% of the projected endpoint. With one observation and no usable reference there is no next forecast. The full trajectory joins the latest measurement, locked scheduled target and plateau, then extends through at least day 35 and ten days beyond plateau. Interval bars share trajectory breakpoints. Their integral equals the change in forecast length.

A scenario range is an exploration of possible endpoints, not a confidence interval. Low and provisional confidence labels depend on data volume and elapsed days. A flat forecast says nothing about tissue hardening.

Scores match eligible observations to stored future targets. Original signed error uses the archived prediction. Aligned error interpolates the archived curve at the actual observation time. Approximate-time outcomes and legacy forecasts with unverified ordering do not enter the aggregate. Small samples are descriptive.

`historical_blend_v2` fits endpoint and duration together whenever a reference
and emergence measurement are available. It anchors duration to the reference
duration, raised to the feasible lower bound if needed, with a quadratic penalty.
The penalty scale ranges from 2% to 20% of reference duration. It increases
continuously with reference coverage and with shape sensitivity to duration
after removing the component explained by an endpoint change. Sensitivity uses
a symmetric finite window around reference duration so crossing a reference knot
does not abruptly change the penalty. The optimizer checks three starting
durations and chooses the lowest objective among converged fits.

Forecast issuance stores fit diagnostics, including the regularization scale,
fit residuals, active bounds, endpoint blend and fixed-duration alternatives.
The alternatives are sensitivity checks. The confidence label uses duration
information and the observation count and is qualitative. The endpoint floor is
the largest observation in the current cycle. Previous forecasts place no floor
on the new endpoint. Archived v1 evidence stays immutable and can still be
selected in the Dashboard. Existing forecasts switch versions when a new
forecast is calculated.

Tip damage starts a separate remaining-blade estimate. The latest intact
forecast issued before the first recorded break stays visible on the Dashboard.
The first estimate is the measured remaining blade plus the growth that the
archived curve still projects. Subsequent readings adjust projected remaining
growth using observed versus expected gain since the break, weighted by the
observation span and amount of expected growth. A separately marked new break
resets this comparison. After the reference curve plateaus, the estimate
tracks the last measured remaining length until a final length is confirmed.
Damaged readings stay out of the intact model and its scores.

The Collection illustration divides the final-length forecast into six
probability bands using the 10th, 25th, 50th, 75th and 90th percentiles.
It treats the current expected endpoint as the median and applies a lognormal
distribution to the growth remaining above the latest reading. Dispersion
widens with recent daily growth-rate variation and has a larger minimum for
damaged leaves. Bands use the remaining-blade model after a documented break,
conditional on no additional damage. The rates only include intervals of six
hours or more. These estimates have not been calibrated against historical
outcomes. The diagram caps the plotted top band at the 99th percentile for
readability, while the upper band label remains open-ended.

### Blade width

Measure across the widest part of the blade. An observation can hold length and
width in the same entry, retaining their original units. To backfill width,
replace the reading at its timestamp and leave length blank. A replacement
retains the existing width unless a new width or an explicit removal is supplied.
Final width is recorded in the lifecycle form and does not infer a value from
photos or old length readings.

The Dashboard archives a provisional width projection with new intact length
forecasts after at least three paired measurements. It uses the median
width-to-length ratio from up to six recent pairs to estimate next and final
width. Width observations remain visible after tip damage. The width projection
does not extrapolate from the damaged blade's remaining length. Width bands are
conditional model estimates based on recent width velocity and are not calibrated.
Width benchmarks require at least ten distinct opted-in growers with recorded
final widths. Personal and consented exports include recorded widths.
