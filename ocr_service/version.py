"""Version of this build. The installer build replaces "dev" with the release number (e.g. 0.1.17)."""

VERSION = "dev"

# Raise this when field finding or the name/number/date suggestions change, so that documents read by an
# older version get the newer suggestions when they are opened (their text is not read again).
FIELDS_VERSION = 17
