"""Tests keep their hands off the user's memory and reminders."""
import os
import tempfile

os.environ["LUK_DATA"] = tempfile.mkdtemp(prefix="luk-test-")
