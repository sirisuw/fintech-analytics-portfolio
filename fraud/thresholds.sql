-- An alert is assigned when score >= the selected cutoff.
WITH per_day AS (
    SELECT threshold, day,
           COUNT(*) FILTER (WHERE score >= threshold AND outcome = 1) AS tp,
           COUNT(*) FILTER (WHERE score >= threshold AND outcome = 0) AS fp,
           COUNT(*) FILTER (WHERE score < threshold AND outcome = 1) AS fn,
           COUNT(*) FILTER (WHERE score < threshold AND outcome = 0) AS tn
    FROM thresholds CROSS JOIN scores
    GROUP BY threshold, day
), totals AS (
    SELECT threshold, COUNT(*) AS days,
           SUM(tp) AS tp, SUM(fp) AS fp, SUM(fn) AS fn, SUM(tn) AS tn,
           SUM(tp + fp) AS alerts,
           COUNT(*) FILTER (WHERE tp + fp > :capacity) AS days_over_capacity,
           MAX(tp + fp) AS peak_alerts
    FROM per_day
    GROUP BY threshold
)
SELECT *,
       1.0 * tp / NULLIF(alerts, 0) AS precision,
       1.0 * tp / NULLIF(tp + fn, 0) AS recall,
       alerts * :review_cost + fn * :miss_cost AS cost
FROM totals
ORDER BY threshold;

