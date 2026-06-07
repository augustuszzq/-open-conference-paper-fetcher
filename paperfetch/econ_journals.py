from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable


TIER_ORDER = ("TOP", "A_PLUS", "A", "A_MINUS", "B")
TIER_LABELS = {
    "TOP": "TOP",
    "A_PLUS": "A+",
    "A": "A",
    "A_MINUS": "A-",
    "B": "B",
}


@dataclass(frozen=True)
class JournalSpec:
    title: str
    tier: str
    aliases: tuple[str, ...] = ()

    @property
    def code(self) -> str:
        return journal_code(self.title)

    @property
    def query_titles(self) -> tuple[str, ...]:
        candidates = [self.title, *self.aliases]
        if not self.title.lower().startswith("the "):
            candidates.append(f"The {self.title}")
        return tuple(unique_preserve_order(candidates))

    @property
    def normalized_match_titles(self) -> set[str]:
        titles = set(self.query_titles)
        for title in list(titles):
            if title.lower().startswith("the "):
                titles.add(title[4:])
        return {normalize_journal_title(title) for title in titles}


def unique_preserve_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def normalize_journal_title(title: str) -> str:
    text = unicodedata.normalize("NFKD", title or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("&", " and ")
    text = text.lower()
    text = re.sub(r"^the\s+", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def journal_code(title: str) -> str:
    normalized = normalize_journal_title(title)
    return "_".join(normalized.upper().split())


def normalize_tier(value: str) -> str:
    raw = value.strip().upper().replace(" ", "")
    if raw == "A+":
        return "A_PLUS"
    if raw == "A-":
        return "A_MINUS"
    normalized = raw.replace("-", "_").replace("+", "_PLUS")
    normalized = normalized.replace(" ", "_")
    aliases = {
        "TOP": "TOP",
        "A_PLUS": "A_PLUS",
        "APLUS": "A_PLUS",
        "A": "A",
        "A_MINUS": "A_MINUS",
        "AMINUS": "A_MINUS",
        "B": "B",
    }
    if normalized not in aliases:
        raise ValueError(f"unknown tier {value!r}; expected one of TOP, A+, A, A-, B")
    return aliases[normalized]


def spec_exactly_matches_filter(spec: JournalSpec, value: str) -> bool:
    needle = normalize_journal_title(value)
    if not needle:
        return False
    if needle == normalize_journal_title(spec.code):
        return True
    candidates = {normalize_journal_title(spec.title), *spec.normalized_match_titles}
    return needle in candidates


def spec_matches_filter(spec: JournalSpec, value: str) -> bool:
    needle = normalize_journal_title(value)
    if not needle:
        return False
    if spec_exactly_matches_filter(spec, value):
        return True
    candidates = {normalize_journal_title(spec.title), *spec.normalized_match_titles}
    return any(needle in candidate for candidate in candidates)


ECON_JOURNALS: tuple[JournalSpec, ...] = (
    JournalSpec("American Economic Review", "TOP"),
    JournalSpec("Econometrica", "TOP"),
    JournalSpec("Journal of Political Economy", "TOP"),
    JournalSpec("Quarterly Journal of Economics", "TOP"),
    JournalSpec("Review of Economic Studies", "TOP"),
    JournalSpec("American Economic Journal: Applied Economics", "A_PLUS"),
    JournalSpec("American Economic Journal: Economic Policy", "A_PLUS"),
    JournalSpec("American Economic Journal: Macroeconomics", "A_PLUS"),
    JournalSpec("American Economic Journal: Microeconomics", "A_PLUS"),
    JournalSpec("Economic Journal", "A_PLUS"),
    JournalSpec("International Economic Review", "A_PLUS"),
    JournalSpec("Journal of Accounting and Economics", "A_PLUS"),
    JournalSpec("Journal of Development Economics", "A_PLUS"),
    JournalSpec("Journal of Econometrics", "A_PLUS"),
    JournalSpec("Journal of Economic Theory", "A_PLUS"),
    JournalSpec("Journal of the European Economic Association", "A_PLUS"),
    JournalSpec("Journal of Finance", "A_PLUS"),
    JournalSpec("Journal of Financial and Quantitative Analysis", "A_PLUS"),
    JournalSpec("Journal of Financial Economics", "A_PLUS"),
    JournalSpec("Journal of International Economics", "A_PLUS"),
    JournalSpec("Journal of Labor Economics", "A_PLUS"),
    JournalSpec("Journal of Monetary Economics", "A_PLUS"),
    JournalSpec("Journal of Public Economics", "A_PLUS"),
    JournalSpec("Journal of the American Statistical Association", "A_PLUS"),
    JournalSpec("Management Science", "A_PLUS"),
    JournalSpec("RAND Journal of Economics", "A_PLUS"),
    JournalSpec("Review of Economics and Statistics", "A_PLUS"),
    JournalSpec("Review of Financial Studies", "A_PLUS"),
    JournalSpec("Theoretical Economics", "A_PLUS"),
    JournalSpec("Canadian Journal of Economics", "A"),
    JournalSpec("Games and Economic Behavior", "A"),
    JournalSpec("Journal of Banking and Finance", "A"),
    JournalSpec("Journal of Business & Economic Statistics", "A", aliases=("Journal of Business and Economic Statistics",)),
    JournalSpec("Journal of Comparative Economics", "A"),
    JournalSpec("Journal of Corporate Finance", "A"),
    JournalSpec("Journal of Economic Behavior and Organization", "A"),
    JournalSpec("Journal of Environmental Economics and Management", "A"),
    JournalSpec("Journal of Health Economics", "A"),
    JournalSpec("Journal of Human Resources", "A"),
    JournalSpec("Journal of Industrial Economics", "A"),
    JournalSpec("Review of Economic Dynamics", "A"),
    JournalSpec("Review of Finance", "A"),
    JournalSpec("Review of International Economics", "A"),
    JournalSpec("American Journal of Agricultural Economics", "A_MINUS"),
    JournalSpec("Brookings Papers on Economic Activity", "A_MINUS"),
    JournalSpec("Econometric Theory", "A_MINUS"),
    JournalSpec("Economic Theory", "A_MINUS"),
    JournalSpec("European Economic Review", "A_MINUS"),
    JournalSpec("Experimental Economics", "A_MINUS"),
    JournalSpec("Explorations in Economic History", "A_MINUS"),
    JournalSpec("Financial Analysts Journal", "A_MINUS"),
    JournalSpec("Financial Management", "A_MINUS"),
    JournalSpec("International Journal of Industrial Organization", "A_MINUS"),
    JournalSpec("Journal of Applied Econometrics", "A_MINUS"),
    JournalSpec("Journal of Business Finance & Accounting", "A_MINUS", aliases=("Journal of Business Finance and Accounting",)),
    JournalSpec("Journal of Derivatives", "A_MINUS"),
    JournalSpec("Journal of Economic Dynamics & Control", "A_MINUS", aliases=("Journal of Economic Dynamics and Control",)),
    JournalSpec("Journal of Economic Education", "A_MINUS"),
    JournalSpec("Journal of Economic Growth", "A_MINUS"),
    JournalSpec("Journal of Economic History", "A_MINUS"),
    JournalSpec("Journal of Economic Literature", "A_MINUS"),
    JournalSpec("Journal of Economic Perspectives", "A_MINUS"),
    JournalSpec("Journal of Economics and Management Strategy", "A_MINUS", aliases=("Journal of Economics & Management Strategy",)),
    JournalSpec("Journal of Empirical Finance", "A_MINUS"),
    JournalSpec("Journal of Evolutionary Economics", "A_MINUS"),
    JournalSpec("Journal of Financial Econometrics", "A_MINUS"),
    JournalSpec("Journal of Financial Intermediation", "A_MINUS"),
    JournalSpec("Journal of Financial Markets", "A_MINUS"),
    JournalSpec("Journal of Futures Markets", "A_MINUS"),
    JournalSpec("Journal of International Money and Finance", "A_MINUS"),
    JournalSpec("Journal of Law & Economics", "A_MINUS", aliases=("Journal of Law and Economics",)),
    JournalSpec("Journal of Mathematical Economics", "A_MINUS"),
    JournalSpec("Journal of Money, Credit and Banking", "A_MINUS"),
    JournalSpec("Journal of Population Economics", "A_MINUS"),
    JournalSpec("Journal of Urban Economics", "A_MINUS"),
    JournalSpec("Mathematical Finance", "A_MINUS"),
    JournalSpec("National Tax Journal", "A_MINUS"),
    JournalSpec("Pacific-Basin Finance Journal", "A_MINUS"),
    JournalSpec("Quantitative Economics", "A_MINUS"),
    JournalSpec("Regional Science and Urban Economics", "A_MINUS"),
    JournalSpec("Scandinavian Journal of Economics", "A_MINUS"),
    JournalSpec("The World Economy", "A_MINUS"),
    JournalSpec("American Economic Review: Papers and Proceedings", "B"),
    JournalSpec("Applied Economics", "B"),
    JournalSpec("British Journal of Industrial Relations", "B"),
    JournalSpec("China Economic Review", "B"),
    JournalSpec("Contemporary Economic Policy", "B"),
    JournalSpec("Corporate Governance: An International Review", "B"),
    JournalSpec("Econometrics Journal", "B"),
    JournalSpec("Economic Development and Cultural Change", "B"),
    JournalSpec("Economic History Review", "B"),
    JournalSpec("Economic Inquiry", "B"),
    JournalSpec("Economic Record", "B"),
    JournalSpec("Economica", "B"),
    JournalSpec("Economics Letters", "B"),
    JournalSpec("Economics of Transition", "B"),
    JournalSpec("Emerging Markets Finance and Trade", "B"),
    JournalSpec("Energy Journal", "B"),
    JournalSpec("European Journal of Finance", "B"),
    JournalSpec("Europe-Asia Studies", "B"),
    JournalSpec("Finance Research Letters", "B"),
    JournalSpec("Fiscal Studies", "B"),
    JournalSpec("Health Economics", "B"),
    JournalSpec("IMF Economic Review", "B"),
    JournalSpec("Industrial & Labor Relations Review", "B", aliases=("Industrial and Labor Relations Review", "ILR Review")),
    JournalSpec("International Finance", "B"),
    JournalSpec("International Journal of Game Theory", "B"),
    JournalSpec("International Review of Economics & Finance", "B", aliases=("International Review of Economics and Finance",)),
    JournalSpec("Journal of Agricultural Economics", "B"),
    JournalSpec("Journal of Economics", "B"),
    JournalSpec("Journal of Economic Psychology", "B"),
    JournalSpec("Journal of Financial Services Research", "B"),
    JournalSpec("Journal of Institutional and Theoretical Economics", "B"),
    JournalSpec("Journal of International Trade & Economic Development", "B", aliases=("Journal of International Trade and Economic Development",)),
    JournalSpec(
        "Journal of Law, Economics, & Organization",
        "B",
        aliases=("Journal of Law, Economics, and Organization", "The Journal of Law, Economics, and Organization"),
    ),
    JournalSpec("Journal of Macroeconomics", "B"),
    JournalSpec("Journal of Portfolio Management", "B"),
    JournalSpec("Journal of Real Estate Finance and Economics", "B"),
    JournalSpec("Journal of Regional Science", "B"),
    JournalSpec("Journal of Regulatory Economics", "B"),
    JournalSpec("Journal of Risk and Insurance", "B"),
    JournalSpec("Journal of Risk and Uncertainty", "B"),
    JournalSpec("Journal of Transport Economics and Policy", "B"),
    JournalSpec("Land Economics", "B"),
    JournalSpec("Macroeconomic Dynamics", "B"),
    JournalSpec("Mathematical Social Sciences", "B"),
    JournalSpec("North American Journal of Economics and Finance", "B"),
    JournalSpec("Oxford Bulletin of Economics and Statistics", "B"),
    JournalSpec("Oxford Economic Papers", "B"),
    JournalSpec("Oxford Review of Economic Policy", "B"),
    JournalSpec("Public Choice", "B"),
    JournalSpec("Real Estate Economics", "B"),
    JournalSpec("Review of Economic Design", "B"),
    JournalSpec("Review of Income and Wealth", "B"),
    JournalSpec("Scottish Journal of Political Economy", "B"),
    JournalSpec("Social Choice and Welfare", "B"),
    JournalSpec("Southern Economic Journal", "B"),
    JournalSpec("Theory and Decision", "B"),
    JournalSpec("World Bank Economic Review", "B"),
    JournalSpec("World Development", "B"),
)
