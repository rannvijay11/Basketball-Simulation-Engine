"""Default NBA-style simulation settings.

The model is intentionally simple and dependency-free: possessions/pace drive
scoring, with Gaussian noise around team offensive/defensive strength.
"""

# League-average NBA-ish baseline (per team, per game).
DEFAULT_PACE = 99.5
DEFAULT_OFF_RATING = 114.5  # points per 100 possessions
DEFAULT_DEF_RATING = 114.5
DEFAULT_HOME_COURT_POINTS = 2.5

# Randomness (points) around expected score.
SCORE_STD_DEV = 11.5
MIN_POINTS = 70
MAX_POINTS = 170

# Regulation / overtime.
REGULATION_MINUTES = 48
OVERTIME_MINUTES = 5

# Play-by-play tuning.
PLAYBYPLAY_SCORE_CALIBRATION = 0.995
