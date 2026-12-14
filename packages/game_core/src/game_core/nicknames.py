"""What makes a nickname acceptable, and when two are the same."""

import unicodedata

MAX_NICKNAME = 20

# Two invisible characters that some scripts and emoji need to look
# right: the zero-width non-joiner and joiner.
_JOINERS = "\u200c\u200d"

# Unicode categories that can't be seen, or that break up a line:
# control, format (such as text-direction overrides), surrogate, and
# line and paragraph separators.
_HIDDEN = {"Cc", "Cf", "Cs", "Zl", "Zp"}

# Characters that Unicode counts as letters or symbols, but that show
# as a blank: four Hangul fillers and the empty Braille pattern.
_BLANKS = "\u115f\u1160\u3164\uffa0\u2800"


def _can_be_seen(character: str) -> bool:
    """Say whether a character shows something by itself.

    Args:
        character (str): One character.

    Returns:
        bool: True for letters, numbers, punctuation and symbols;
            False for spaces, joiners, and accents, which need a
            letter to sit on.
    """
    return unicodedata.category(character)[0] in "LNPS" and character not in _BLANKS


def clean_nickname(text: str) -> str | None:
    """Trim a nickname, or refuse it.

    Args:
        text (str): What the player typed.

    Returns:
        str | None: The nickname to use, or None if it is over 20
            characters, has nothing that can be seen, or holds hidden
            characters that could scramble the leaderboard.
    """
    nickname = unicodedata.normalize("NFC", text.strip())
    visible = nickname.translate(dict.fromkeys(map(ord, _JOINERS)))
    if len(nickname) > MAX_NICKNAME or not any(map(_can_be_seen, visible)):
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
