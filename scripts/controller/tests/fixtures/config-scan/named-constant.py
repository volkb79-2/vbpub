# The constants in this file are the POINT: the scanners must FIND them.
import os

LIMIT = 150_000
value = os.environ.get("PI_CTL_COMPACT_AT", LIMIT)
