# Modeling

Elapsed time uses UTC instants divided by 86,400 seconds. Calendar targets are built in the owner’s time zone and saved in UTC. During an observed interval the reported velocity is the inch gain divided by elapsed days. Observed markers and interpolated lines identify distinct data quality.

The model first searches for an eligible mature cycle from the same specimen, then the same species. It retains measured anchors and uses a nondecreasing piecewise-linear reference shape. It archives constant-ratio and, for matching warocqueanum, square-hypothesis baselines when it first has sufficient inputs. The square hypothesis uses a coefficient of one per inch as an experimental scenario.

`historical_blend_v1` applies soft-L1 least squares to the reference-shaped observation residuals, scaled by 0.125 inches and square root of the noninitial observation count. It uses endpoint and duration priors with scales of two inches and five days and weights both prior residuals equally. Duration is fixed early. The final estimate blends the fitted result with the baseline prior, rounds to the product resolution, and remains at least as large as the largest observed length. No reference and emergence pair means final size is unavailable until confirmed.

The next measurement combines the duration-weighted mean of up to three recent intervals with the projected reference slope. Recent weight is 0.8 while expanding and 0.5 after 80% of the projected endpoint. With one observation and no usable reference there is no next forecast. The full trajectory joins the latest measurement, locked scheduled target and plateau, then extends through at least day 35 and ten days beyond plateau. Interval bars share trajectory breakpoints. Their integral equals the change in forecast length.

A scenario range is an exploration of possible endpoints, not a confidence interval. Low and provisional confidence labels depend on data volume and elapsed days. A flat forecast says nothing about tissue hardening.

Scores match eligible observations to stored future targets. Original signed error uses the archived prediction. Aligned error interpolates the archived curve at the actual observation time. Approximate-time outcomes and legacy forecasts with unverified ordering do not enter the aggregate. Small samples are descriptive.
