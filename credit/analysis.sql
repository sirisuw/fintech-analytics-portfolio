-- Scores and outcomes are kept at one row per simulated loan.
CREATE TABLE scored_loans (
    loan_id INTEGER PRIMARY KEY,
    cohort TEXT NOT NULL,
    vintage TEXT NOT NULL,
    score REAL NOT NULL CHECK (score BETWEEN 0 AND 1),
    defaulted INTEGER NOT NULL CHECK (defaulted IN (0, 1))
);

CREATE VIEW evaluation_rows AS
SELECT loan_id, 'all' AS cohort, score, defaulted FROM scored_loans
UNION ALL
SELECT loan_id, cohort, score, defaulted FROM scored_loans;

CREATE VIEW score_bands AS
WITH bands AS (
    SELECT *, CASE
        WHEN score < 0.05 THEN 1
        WHEN score < 0.10 THEN 2
        WHEN score < 0.20 THEN 3
        WHEN score < 0.35 THEN 4
        ELSE 5
    END AS band
    FROM evaluation_rows
)
SELECT cohort, band, count(*) AS loans, sum(defaulted) AS defaults,
       avg(score) AS mean_score
FROM bands
GROUP BY cohort, band;

-- One row at each distinct score makes ties count as half a pair for AUC.
-- KS is the largest gap between the two cumulative score distributions.
CREATE VIEW ranking_metrics AS
WITH score_groups AS (
    SELECT cohort, score, sum(defaulted) AS positives,
           count(*) - sum(defaulted) AS negatives
    FROM evaluation_rows
    GROUP BY cohort, score
), cumulative AS (
    SELECT *,
           sum(positives) OVER by_score AS positives_through,
           sum(negatives) OVER by_score AS negatives_through,
           sum(positives) OVER by_cohort AS total_positives,
           sum(negatives) OVER by_cohort AS total_negatives
    FROM score_groups
    WINDOW by_cohort AS (PARTITION BY cohort),
           by_score AS (PARTITION BY cohort ORDER BY score ROWS UNBOUNDED PRECEDING)
)
SELECT cohort, max(total_positives + total_negatives) AS loans,
       max(total_positives) AS defaults,
       1.0 * sum(positives * (negatives_through - 0.5 * negatives))
           / nullif(max(total_positives) * max(total_negatives), 0) AS auc,
       max(abs(1.0 * positives_through / nullif(total_positives, 0)
             - 1.0 * negatives_through / nullif(total_negatives, 0))) AS ks
FROM cumulative
GROUP BY cohort;
