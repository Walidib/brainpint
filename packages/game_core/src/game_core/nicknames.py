"""What makes a nickname acceptable, and when two are the same."""

import unicodedata

MAX_NICKNAME = 20

# Two invisible characters that some scripts and emoji need to look
# right: the zero-width non-joiner and joiner.
_JOINERS = "‌‍"

# Unicode categories that can't be seen, or that break up a line:
# control, format (such as text-direction overrides), surrogate, and
# line and paragraph separators.
_HIDDEN = {"Cc", "Cf", "Cs", "Zl", "Zp"}


def clean_nickname(text: str) -> str | None:
    """Trim a nickname, or refuse it.

    Args:
        text (str): What the player typed.

    Returns:
        str | None: The nickname to use, or None if it is empty, over
            20 characters, or holds hidden characters that could make
            it blank or scramble the leaderboard.
    """
    nickname = unicodedata.normalize("NFC", text.strip())
    visible = nickname.translate(dict.fromkeys(map(ord, _JOINERS)))
    if not visible or len(nickname) > MAX_NICKNAME:
        return None
    if any(unicodedata.category(character) in _HIDDEN for character in visible):
        return None
    return nickname


def nickname_key(nickname: str) -> str:
    """Give the form of a nickname used to compare and sort it.

    Args:
        nickname (str): A nickname from `clean_nickname()`.

    Returns:
        str: The same for nicknames that differ only in case, in how
            their characters are encoded, or in invisible joiners.
    """
    visible = nickname.translate(dict.fromkeys(map(ord, _JOINERS)))
    return unicodedata.normalize("NFKC", visible).casefold()
