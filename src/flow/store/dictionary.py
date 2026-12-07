"""Personal dictionary: names/jargon, optional spoken->written replacements, priority stars."""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from flow.store.db import Database
from flow.store.fuzzy import Target, make_target, replace_similar
from flow.store.terms import COMMON_WORDS, candidate_terms

HISTORY_SCAN = 3000  # recent dictations read to tell an everyday word from a name
EVERYDAY_MIN_LOWER = 2  # lowercase sightings needed before a learned capital is set aside
_TITLE_WORD = re.compile(r"[A-Z][a-z]+")
_SENTENCE_START = re.compile(r"(?:^|[.!?]\s+|\n\s*)$")
_TOKEN = re.compile(r"[\w'-]+")  # a whole word, as the learned-capital check counts it

MAX_LEN = 80
AUTO_MIN_DICTATIONS = 3  # a term must show up in this many separate dictations to be learned
AUTO_MAX_ENTRIES = 200
AUTO_STALE_DAYS = 90  # learned words nobody has used for this long are dropped
_TRUE = {"1", "true", "yes", "y", "*", "star", "starred"}


@dataclass(frozen=True)
class DictEntry:
    id: int
    written: str
    spoken: str | None
    starred: bool
    uses: int
    auto: bool = False  # learned automatically rather than typed in by the user


@dataclass(frozen=True)
class Replacement:
    heard: str
    written: str
    count: int
    blocked: bool


def _stamp(when: datetime | None = None) -> str:
    """Timestamp in the same format SQLite CURRENT_TIMESTAMP uses, so strings compare correctly."""
    return (when or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def _clean(value: str | None) -> str | None:
    value = " ".join((value or "").split())
    return value[:MAX_LEN] or None


class DictionaryStore:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._regex: re.Pattern[str] | None = None
        self._map: dict[str, str] = {}
        self._targets: list[Target] = []
        self._known: set[str] = set()
        self._blocked: set[tuple[str, str]] = set()
        self.fuzzy = True  # also replace words that merely sound like a dictionary word

    # -- CRUD ---------------------------------------------------------------------------
    def add(
        self, written: str, spoken: str | None = None, starred: bool = False, auto: bool = False
    ) -> DictEntry:
        """Insert or update (matching ``written`` case-insensitively).

        A word added by hand is no longer "auto", and is allowed back after being rejected.
        """
        w = _clean(written)
        if not w:
            raise ValueError("word must not be empty")
        s = _clean(spoken)
        self.db.execute(
            "INSERT INTO dictionary (written, spoken, starred, auto) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(written) DO UPDATE SET written = excluded.written, "
            "spoken = excluded.spoken, starred = excluded.starred, auto = excluded.auto",
            (w, s, int(starred), int(auto)),
        )
        if not auto:
            self.db.execute("DELETE FROM rejected WHERE term = ?", (w,))
        self._regex = None
        return self.get(w)  # type: ignore[return-value]

    def get(self, written: str) -> DictEntry | None:
        rows = self.db.query("SELECT * FROM dictionary WHERE written = ?", (written,))
        return self._entry(rows[0]) if rows else None

    def delete(self, written: str) -> bool:
        """Remove a word. A deleted learned word is remembered so it is not learned again."""
        entry = self.get(written)
        if entry is not None and entry.auto:
            self.db.execute("INSERT OR IGNORE INTO rejected (term) VALUES (?)", (entry.written,))
        cur = self.db.execute("DELETE FROM dictionary WHERE written = ?", (written,))
        self._regex = None
        return cur.rowcount > 0

    def set_starred(self, written: str, starred: bool) -> None:
        self.db.execute(
            "UPDATE dictionary SET starred = ? WHERE written = ?", (int(starred), written)
        )

    def list(self, search: str = "") -> list[DictEntry]:
        like = f"%{search.strip()}%"
        rows = self.db.query(
            "SELECT * FROM dictionary WHERE written LIKE ? OR IFNULL(spoken, '') LIKE ? "
            "ORDER BY starred DESC, written COLLATE NOCASE",
            (like, like),
        )
        return [self._entry(r) for r in rows]

    @staticmethod
    def _entry(r) -> DictEntry:  # noqa: ANN001
        return DictEntry(
            r["id"], r["written"], r["spoken"], bool(r["starred"]), r["uses"], bool(r["auto"])
        )

    # -- feeding the models -------------------------------------------------------------
    def words_for_prompt(self, limit: int = 60) -> list[str]:
        """Written forms, starred first, then most used. Used for Whisper and the LLM."""
        rows = self.db.query(
            "SELECT written FROM dictionary WHERE auto = 0 OR uses >= 2 "  # learned: earn it
            "ORDER BY starred DESC, uses DESC, IFNULL(last_used, '') DESC, "
            "written COLLATE NOCASE LIMIT ?",
            (limit,),
        )
        return [r["written"] for r in rows]

    # -- replacements -------------------------------------------------------------------
    def _everyday_words(self, words: list[str]) -> set[str]:
        """Learned capitals the speech model itself writes in lowercase at least as often.

        A word Whisper capitalised a few times mid-sentence (inside a product name, say) gets
        learned; if it writes the same word in lowercase just as often, it is an everyday word
        and must not be capitalised everywhere. Measured on real use: everyday words were written
        lowercase 15 to 650 times, names never. Counts come from the raw text in History; with
        no history, nothing changes.
        """
        plain = [w for w in words if _TITLE_WORD.fullmatch(w)]
        if not plain:
            return set()
        recent = "SELECT raw FROM history ORDER BY id DESC LIMIT ?"
        raws = [r["raw"] or "" for r in self.db.query(recent, (HISTORY_SCAN,))]
        # one pass over the text for all words: a regex per word took seconds on a long history
        wanted = {w.lower(): w for w in plain}
        lower = dict.fromkeys(plain, 0)
        cap = dict.fromkeys(plain, 0)
        for raw in raws:
            for m in _TOKEN.finditer(raw):
                token = m.group(0)
                w = wanted.get(token.lower())
                if w is None or token not in (w, w.lower()):
                    continue
                if _SENTENCE_START.search(raw, max(0, m.start() - 64), m.start()):
                    continue  # a capital that starts a sentence says nothing
                if token == w:
                    cap[w] += 1
                else:
                    lower[w] += 1
        return {w for w in plain if lower[w] >= EVERYDAY_MIN_LOWER and lower[w] >= cap[w]}

    def _build(self) -> None:
        mapping: dict[str, str] = {}
        entries = self.list()
        everyday = self._everyday_words([e.written for e in entries if e.auto])
        for e in entries:
            if e.auto and e.written.casefold() in COMMON_WORDS:
                continue  # a learned "And" must never capitalise every "and"
            if e.auto and e.written in everyday:
                continue  # nor a learned "Code" every "code"
            mapping[e.written.casefold()] = e.written  # fixes casing of the word itself
            if "-" in e.written:  # Whisper often hears "faster-whisper" as "faster whisper"
                mapping.setdefault(e.written.replace("-", " ").casefold(), e.written)
        for e in self.list():
            if e.spoken:
                mapping[e.spoken.casefold()] = e.written
        self._map = mapping
        entries = self.list()
        # sound matching only uses words the user typed in; learned words just fix casing
        self._targets = [tg for e in entries if not e.auto and (tg := make_target(e.written))]
        self._blocked = {
            (r['heard'].lower(), r['written'].lower())
            for r in self.db.query('SELECT heard, written FROM auto_replacements WHERE blocked = 1')
        }
        self._known = {
            w.lower()
            for e in entries
            for w in re.findall(r"[A-Za-z']+", f"{e.written} {e.spoken or ''}")
        }
        keys = sorted(mapping, key=len, reverse=True)
        self._regex = (
            re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, keys)) + r")(?!\w)", re.IGNORECASE)
            if keys
            else None
        )

    def apply_replacements(self, text: str) -> tuple[str, list[str]]:
        """Replace spoken forms / fix casing. Returns (new_text, written words that matched)."""
        if self._regex is None:
            self._build()
        if self._regex is None or not text:
            return text, []
        hits: list[str] = []

        def sub(m: re.Match[str]) -> str:
            written = self._map[m.group(0).casefold()]
            hits.append(written)
            return written

        text = self._regex.sub(sub, text)
        if self.fuzzy:
            text, similar = replace_similar(text, self._targets, self._known, self._blocked)
            self._log_replacements(similar)
            hits += [written for _heard, written in similar]
        return text, hits

    # -- automatic replacements: log and stop -------------------------------------------
    def _log_replacements(self, pairs: list[tuple[str, str]]) -> None:
        now = _stamp()
        for heard, written in pairs:
            self.db.execute(
                "INSERT INTO auto_replacements (heard, written, last_at) VALUES (?, ?, ?) "
                "ON CONFLICT(heard, written) DO UPDATE SET count = count + 1, last_at = ?",
                (heard.lower(), written, now, now),
            )

    def replacement_log(self) -> list[Replacement]:
        rows = self.db.query(
            "SELECT heard, written, count, blocked FROM auto_replacements "
            "ORDER BY blocked, last_at DESC LIMIT 50"
        )
        return [Replacement(r["heard"], r["written"], r["count"], bool(r["blocked"])) for r in rows]

    def set_replacement_blocked(self, heard: str, written: str, blocked: bool) -> None:
        """Stop (or allow again) one automatic replacement; other words are not affected."""
        self.db.execute(
            "UPDATE auto_replacements SET blocked = ? WHERE heard = ? AND written = ?",
            (int(blocked), heard, written),
        )
        self._regex = None

    def record_use(self, words: list[str]) -> None:
        now = _stamp()
        for w in set(words):
            self.db.execute(
                "UPDATE dictionary SET uses = uses + 1, last_used = ? WHERE written = ?", (now, w)
            )

    # -- learning -----------------------------------------------------------------------
    def learn(
        self,
        text: str,
        min_dictations: int = AUTO_MIN_DICTATIONS,
        add: bool = True,
        report: bool = True,
    ) -> list[str]:
        """Count the names and jargon in one finished dictation; act on the ones said repeatedly.

        Only single terms and counters are stored, never the sentence. A term that reached the
        threshold is added to the dictionary (``add``) or just returned so the caller can ask the
        user first (its counter restarts, so it is not offered again straight away). With
        ``report=False`` sightings are counted but nothing is added or returned.
        """
        reached: list[str] = []
        now = _stamp()
        for term in candidate_terms(text):
            if self.get(term) is not None or self._is_rejected(term):
                continue
            self.db.execute(
                "INSERT INTO learned (term, count, last_seen) VALUES (?, 1, ?) "
                "ON CONFLICT(term) DO UPDATE SET count = count + 1, "
                "last_seen = excluded.last_seen, term = ?",
                (term, now, term),
            )
            row = self.db.query("SELECT count FROM learned WHERE term = ?", (term,))[0]
            if not report or row["count"] < min_dictations:
                continue
            if add:
                if self._auto_count() >= AUTO_MAX_ENTRIES:
                    continue
                self.add(term, auto=True)
            self.db.execute("DELETE FROM learned WHERE term = ?", (term,))
            reached.append(term)
        return reached

    def reject(self, term: str) -> None:
        """Never learn or suggest this term again (until it is added by hand)."""
        self.db.execute("INSERT OR IGNORE INTO rejected (term) VALUES (?)", (term,))
        self.db.execute("DELETE FROM learned WHERE term = ?", (term,))

    def _is_rejected(self, term: str) -> bool:
        return bool(self.db.query("SELECT 1 FROM rejected WHERE term = ?", (term,)))

    def _auto_count(self) -> int:
        return self.db.query("SELECT COUNT(*) AS n FROM dictionary WHERE auto = 1")[0]["n"]

    def prune_stale(self, days: int = AUTO_STALE_DAYS) -> int:
        """Drop learned words unused for ``days`` days, and stale one-off sightings."""
        cutoff = _stamp(datetime.now() - timedelta(days=days))
        cur = self.db.execute(
            "DELETE FROM dictionary WHERE auto = 1 AND "
            "IFNULL(last_used, created_at) < ? AND IFNULL(last_used, created_at) != ''",
            (cutoff,),
        )
        self.db.execute("DELETE FROM learned WHERE last_seen < ?", (cutoff,))
        if cur.rowcount > 0:
            self._regex = None
        return cur.rowcount

    # -- import / export ----------------------------------------------------------------
    def export_json(self) -> str:
        data = [
            {"written": e.written, "spoken": e.spoken, "starred": e.starred} for e in self.list()
        ]
        return json.dumps(data, ensure_ascii=False, indent=2)

    def export_csv(self) -> str:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["written", "spoken", "starred"])
        for e in self.list():
            w.writerow([e.written, e.spoken or "", int(e.starred)])
        return out.getvalue()

    def import_text(self, text: str, fmt: str | None = None) -> tuple[int, int]:
        """Import JSON or CSV text. Returns (imported, skipped)."""
        text = text.lstrip("﻿")
        fmt = fmt or ("json" if text.lstrip().startswith(("[", "{")) else "csv")
        if fmt == "json":
            rows = json.loads(text)
        else:
            rows = list(csv.DictReader(io.StringIO(text)))
        if isinstance(rows, dict):
            rows = [rows]
        ok = bad = 0
        for row in rows:
            row = {str(k).strip().lower(): v for k, v in dict(row).items()}
            written = row.get("written") or row.get("word")
            spoken = row.get("spoken") or row.get("replacement")
            star = row.get("starred", False)
            starred = star if isinstance(star, bool) else str(star).strip().lower() in _TRUE
            try:
                self.add(str(written or ""), str(spoken) if spoken else None, starred)
                ok += 1
            except ValueError:
                bad += 1
        return ok, bad
