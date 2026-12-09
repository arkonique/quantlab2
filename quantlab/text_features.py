"""Deterministic, reviewable text-to-number research features over saved data."""
import base64
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import re
import uuid
from itertools import islice
from bisect import bisect_right

from .store import canonical, digest, utcnow

SCHEMA = "quantlab2.text-feature-preview.v1"
SOURCE_ID = "text_feature_preview"
MAX_TEXT_BYTES = 10 * 1024 * 1024
MAX_DOCUMENT_BYTES = 1024 * 1024
MAX_DOCUMENTS = 1000
MAX_CANDIDATES = 10000
_CODE_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
_CURRENCY = r"(?:US\$|C\$|A\$|NZ\$|HK\$|USD|CAD|EUR|GBP|JPY|CNY|AUD|NZD|CHF|HKD|\$|€|£|¥)"
_MAGNITUDE = r"(?:trillion|billion|million|thousand|tn|bn|mn|mm|[kmbt])(?!\w)"
_FRACTION = r"\d+\s*[/⁄]\s*\d+"
_VULGAR = {"¼": (1, 4), "½": (1, 2), "¾": (3, 4)}
_NUMBER = (r"[+\-−]?(?:\d+(?:[ \t]+|[-−])" + _FRACTION +
           r"|\d*\s*[¼½¾]|" + _FRACTION +
           r"|(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+\-]?\d{1,3})?)")
_UNIT = r"(?:%|percent\b|per\s+cent\b|bps?\b|basis\s+points?\b)"


def _atom(prefix):
    return (r"(?P<" + prefix + "currency>" + _CURRENCY + r")?\s*" +
            r"(?P<" + prefix + "number>" + _NUMBER + r")\s*" +
            r"(?P<" + prefix + "magnitude>" + _MAGNITUDE + r")?\s*" +
            r"(?P<" + prefix + "unit>" + _UNIT + r")?\s*" +
            r"(?P<" + prefix + "currency_end>" + _CURRENCY + r")?")


_NUMBERS = re.compile(r"(?<![\w./⁄])" + _atom("a") + r"(?:\s*(?P<separator>to\b|[–—-])\s*" + _atom("b") + r")?(?!\w|\.\d)", re.I)
_WORDS = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", re.UNICODE)
_MASK = re.compile(r"https?://[^\s<>]+|www\.[^\s<>]+|<[^<>]*>|&(?:#[0-9]+|#x[0-9a-f]+|[a-z][a-z0-9]+);", re.I)
_BLOCK = re.compile(r"<!--|<(?P<block>script|style)\b[^<>]*>", re.I)
_DATES = re.compile(r"\b(?P<iso>\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+\-]\d{2}:?\d{2})?)?)\b|"
                    r"\b(?P<quarter>(?:Q[1-4]\s*(?:FY\s*)?\d{4}|(?:FY\s*)?\d{4}\s*Q[1-4]))\b|"
                    r"\b(?P<month>(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2}(?:,?\s+\d{4})?)\b", re.I)
_NEGATION = {"not", "no", "never", "neither", "nor", "without", "isn't", "wasn't", "didn't"}
_FORECAST = {"expects", "expected", "expect", "forecast", "forecasts", "guidance", "outlook", "projected", "projects", "estimate", "estimates", "anticipates", "could", "would", "may", "will"}
_FACTORS = {"thousand": 1000, "k": 1000, "million": 1000000, "m": 1000000, "mm": 1000000, "mn": 1000000,
            "billion": 1000000000, "b": 1000000000, "bn": 1000000000, "trillion": 1000000000000, "t": 1000000000000, "tn": 1000000000000}
_CURRENCIES = {"US$": "USD", "C$": "CAD", "A$": "AUD", "NZ$": "NZD", "HK$": "HKD", "€": "EUR", "£": "GBP"}


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Select an exact saved dataset or preview ID")
    return value


def _text(value, label, maximum=200, empty=False):
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(label + " must be bounded text")
    value.encode("utf-8")
    return value


def _config(body):
    allowed = {"action", "dataset_ids", "text_fields", "identifier_field", "url_field", "event_time_field", "available_at_field", "company_aliases", "terms", "positive_terms", "negative_terms"}
    if not isinstance(body, dict) or set(body) - allowed:
        raise ValueError("Text preview accepts saved datasets, explicit text/time fields, company aliases, terms and optional directional lexicons")
    identifiers = body.get("dataset_ids")
    if not isinstance(identifiers, list) or not 1 <= len(identifiers) <= 10 or len(set(map(str, identifiers))) != len(identifiers):
        raise ValueError("Select 1 to 10 distinct saved datasets")
    for identifier in identifiers:
        _id(identifier)
    fields = body.get("text_fields", [])
    if not isinstance(fields, list) or len(fields) > 8 or len(set(map(str, fields))) != len(fields):
        raise ValueError("Select at most eight distinct top-level text fields")
    for field in fields:
        _text(field, "Text field")
    config = {"dataset_ids": list(identifiers), "text_fields": list(fields), "company_aliases": {}, "terms": []}
    for field in ("identifier_field", "url_field", "event_time_field", "available_at_field"):
        value = body.get(field, "event_time" if field == "event_time_field" else "available_at" if field == "available_at_field" else None)
        if value is not None:
            _text(value, "Field name")
        config[field] = value
    companies = body.get("company_aliases", {})
    if not isinstance(companies, dict) or len(companies) > 20:
        raise ValueError("Provide at most 20 explicitly identified companies")
    for entity, aliases in sorted(companies.items()):
        _text(entity, "Explicit company/entity ID", 100)
        if not isinstance(aliases, list) or not 1 <= len(aliases) <= 10 or any(not isinstance(alias, str) for alias in aliases) or len({alias.casefold() for alias in aliases}) != len(aliases):
            raise ValueError("Each company needs 1 to 10 distinct text aliases")
        config["company_aliases"][entity] = [_text(alias, "Company alias", 128) for alias in aliases]
    terms = body.get("terms", [])
    if not isinstance(terms, list) or len(terms) > 32 or any(not isinstance(term, str) for term in terms) or len({term.casefold() for term in terms}) != len(terms):
        raise ValueError("Provide at most 32 distinct phrases to count")
    config["terms"] = [_text(term, "Counted term", 128) for term in terms]
    for lexicon_key, label in (("positive_terms", "Positive lexicon term"), ("negative_terms", "Negative lexicon term")):
        if lexicon_key in body and body[lexicon_key] is not None:
            phrases = body[lexicon_key]
            if not isinstance(phrases, list) or len(phrases) > 64 or any(not isinstance(p, str) for p in phrases) or len({p.casefold() for p in phrases}) != len(phrases):
                raise ValueError(f"Provide at most 64 distinct phrases for {lexicon_key}")
            config[lexicon_key] = [_text(p, label, 128) for p in phrases]
    if len(canonical(config)) > 32 * 1024:
        raise ValueError("Text feature configuration exceeds 32 KiB")
    return config


def _masked(text):
    chars = list(text)
    covered = 0
    for match in _BLOCK.finditer(text):
        if match.start() < covered:
            continue
        if match.group().startswith("<!--"):
            closing = text.find("-->", match.end())
            end = len(text) if closing < 0 else closing + 3
        else:
            closing = re.search(r"</" + match.group("block") + r"\s*>", text[match.end():], re.I)
            end = len(text) if closing is None else match.end() + closing.end()
        chars[match.start():end] = " " * (end - match.start())
        covered = end
        if end == len(text):
            break
    return _MASK.sub(lambda match: " " * len(match.group()), "".join(chars))


def _hits(text, phrase):
    matches = list(islice(re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, flags=re.I), MAX_CANDIDATES + 1))
    if len(matches) > MAX_CANDIDATES:
        raise ValueError("A document exceeds 10,000 literal phrase matches; narrow its text")
    return matches


def _definitions(config):
    result = [{"key": key, "label": label, "unit": "count"} for key, label in [
        ("character_count", "Source characters"), ("word_count", "Visible lexical tokens"), ("number_count", "Numeric mentions"),
        ("company_hits", "Configured company alias hits"), ("term_hits", "Configured term hits"),
        ("negation_count", "Negation-word hints"), ("forecast_count", "Forecast/modal-word hints")]]
    result += [{"key": "term_" + str(index) + "_count", "label": "Term: " + term, "unit": "count"} for index, term in enumerate(config["terms"])]
    result += [{"key": "company_" + str(index) + "_count", "label": "Company aliases: " + entity, "unit": "count"} for index, entity in enumerate(config["company_aliases"])]
    if config.get("positive_terms") or config.get("negative_terms"):
        result += [
            {"key": "positive_hits", "label": "Positive-lexicon hits", "unit": "count"},
            {"key": "negative_hits", "label": "Negative-lexicon hits", "unit": "count"},
            {"key": "polarity_spread", "label": "Positive minus negative hits", "unit": "count"},
            {"key": "net_polarity", "label": "Net directional polarity", "unit": "ratio"},
        ]
    return result


def _documents(store, config):
    documents, parents = [], []
    total = 0
    for identifier in config["dataset_ids"]:
        snapshot = store.dataset(identifier)
        metadata, records = snapshot["dataset"], snapshot["records"]
        raw = store.read_blob(metadata["raw_hash"])
        parents.append({"id": identifier, "raw_hash": metadata["raw_hash"], "records_hash": metadata["records_hash"],
                        "metadata_hash": digest(metadata), "simulated": bool(metadata.get("simulated"))})
        file_info = metadata.get("provenance", {}).get("file_import", {})
        file_text = None
        if metadata["source_id"] in {"research_file", "public_file"} and file_info.get("format") == "text":
            from .research_files import get
            _, data = get(store, identifier)
            file_text = data.decode("utf-8")
            records = records[:1]
        elif metadata["source_id"] in {"research_file", "public_file"} and file_info.get("format") in {"pdf", "parquet", "png", "jpeg", "tiff"}:
            raise ValueError("Guided text extraction needs retained UTF-8 text or news fields; PDF/OCR and binary decoding are not bundled by this tool")
        for index, record in enumerate(records):
            if not isinstance(record, dict):
                raise ValueError("Text sources must contain record objects")
            pieces = [record[field] for field in config["text_fields"] if isinstance(record.get(field), str) and record[field].strip()]
            text = file_text if file_text is not None else "\n".join(pieces)
            if not text.strip():
                continue
            encoded = text.encode("utf-8")
            total += len(encoded)
            if len(encoded) > MAX_DOCUMENT_BYTES or total > MAX_TEXT_BYTES or len(documents) >= MAX_DOCUMENTS:
                raise ValueError("Text preview is bounded to 1 MiB per document, 10 MiB total and 1,000 documents")
            checksum = hashlib.sha256(encoded).hexdigest()
            doc_id = digest({"dataset_id": identifier, "row_index": index, "document_sha256": checksum, "text_fields": config["text_fields"]})[:32]
            def field(name):
                value = record.get(config[name]) if config[name] is not None else None
                if name == "identifier_field" and type(value) is int:
                    value = str(value)
                if value is not None and not isinstance(value, str):
                    raise ValueError("Mapped document identifiers, URLs and clocks must be text or unknown")
                maximum = 2048 if name == "url_field" else 500 if name == "identifier_field" else 100
                if value is not None and len(value) > maximum:
                    raise ValueError("Mapped document identifiers, URLs or clocks exceed their length bound")
                return value
            local_clocks = {key: record.get(key) for key in ("retrieved_at", "known_from")}
            if any(value is not None and (not isinstance(value, str) or len(value) > 100) for value in local_clocks.values()):
                raise ValueError("Source receipt clocks must be bounded text or unknown")
            documents.append({"id": doc_id, "document_sha256": checksum, "parent_dataset_id": identifier,
                "source_id": metadata["source_id"], "row_index": index, "identifier": field("identifier_field"), "url": field("url_field"),
                "text": text, "event_time": field("event_time_field"), "available_at": field("available_at_field"),
                **local_clocks})
    if not documents:
        raise ValueError("No saved documents contain the selected text fields; choose explicit news/body fields or a retained UTF-8 text file")
    return documents, parents


def _numeric(value, magnitude):
    if len(value) > 100:
        raise ValueError("Numeric token is too long")
    try:
        token = value.replace(",", "").replace("−", "-").strip()
        sign = -1 if token.startswith("-") else 1
        token = token.lstrip("+-")
        if token[-1:] in _VULGAR:
            numerator, denominator = _VULGAR[token[-1]]
            whole = token[:-1].strip()
            if whole and not whole.isdecimal():
                raise ValueError("Invalid mixed fraction")
            number = Decimal(whole or "0") + Decimal(numerator) / Decimal(denominator)
        elif "/" in token or "⁄" in token:
            fraction = re.fullmatch(r"(?:(\d+)(?:[ \t]+|-))?(\d+)\s*[/⁄]\s*(\d+)", token)
            if fraction is None or Decimal(fraction[3]) == 0:
                raise ValueError("Invalid fraction")
            number = Decimal(fraction[1] or "0") + Decimal(fraction[2]) / Decimal(fraction[3])
        else:
            number = Decimal(token)
        number *= sign * Decimal(_FACTORS.get((magnitude or "").lower(), 1))
        result = float(number)
    except (InvalidOperation, ValueError, OverflowError) as error:
        raise ValueError("Numeric token is outside finite bounds") from error
    if not math.isfinite(result):
        raise ValueError("Numeric token is outside finite bounds")
    return result


def _number_matches(analysis):
    for match in _NUMBERS.finditer(analysis):
        # Never turn an unparsed fraction/ratio tail into its denominator.
        start = min(match.start(name) for name in ("anumber", "bnumber") if match.group(name) is not None)
        end = max(match.end(name) for name in ("anumber", "bnumber") if match.group(name) is not None)
        before, after = start - 1, end
        while before >= 0 and analysis[before].isspace():
            before -= 1
        while after < len(analysis) and analysis[after].isspace():
            after += 1
        if before >= 0 and analysis[before] in "/⁄" or after < len(analysis) and analysis[after] in "/⁄":
            continue
        if match.group("bnumber") is None:
            yield match
            continue
        units = []
        currencies = []
        for prefix in ("a", "b"):
            unit = re.sub(r"\s+", " ", (match.group(prefix + "unit") or "").casefold())
            units.append("percent" if unit in {"%", "percent", "per cent"} else "basis" if unit else None)
            values = [match.group(prefix + key) for key in ("currency", "currency_end")]
            currencies.append({_CURRENCIES.get(value.upper(), value.upper()) for value in values if value})
        incompatible = (units[0] and currencies[1] or units[1] and currencies[0]
                        or units[0] and units[1] and units[0] != units[1])
        explicit = (currencies[0] | currencies[1]) - {"$", "¥"}
        if incompatible or len(explicit) > 1:
            # "grew 12% to USD 3 billion" describes two different measures,
            # not a range with a shared billion/percentage unit.
            first = _NUMBERS.search(analysis, match.start(), match.start("separator"))
            second = _NUMBERS.search(analysis, match.end("separator"), match.end())
            if first:
                yield first
            if second:
                yield second
        else:
            yield match


def _extract(document, config):
    text = document["text"]
    masked = _masked(text)
    words = [match.group().casefold().replace("’", "'") for match in _WORDS.finditer(masked)]
    analysis = list(masked)
    features = {"character_count": len(text), "word_count": len(words), "number_count": 0, "company_hits": 0, "term_hits": 0,
                "negation_count": sum(word in _NEGATION for word in words), "forecast_count": sum(word in _FORECAST for word in words)}
    companies, terms = [], []
    for index, (entity, aliases) in enumerate(config["company_aliases"].items()):
        hits = sorted((match for alias in aliases for match in _hits(masked, alias)), key=lambda match: (match.start(), -len(match.group())))
        selected = []
        for match in hits:
            if not selected or match.start() >= selected[-1].end():
                selected.append(match)
        features["company_" + str(index) + "_count"] = len(selected)
        features["company_hits"] += len(selected)
        for match in selected:
            analysis[match.start():match.end()] = " " * (match.end() - match.start())
        companies += [{"entity_id": entity, "alias": match.group(), "text": text[match.start():match.end()], "start": match.start(), "end": match.end()} for match in selected[:5]]
    for index, phrase in enumerate(config["terms"]):
        hits = _hits(masked, phrase)
        features["term_" + str(index) + "_count"] = len(hits)
        features["term_hits"] += len(hits)
        terms += [{"term": phrase, "text": text[match.start():match.end()], "start": match.start(), "end": match.end()} for match in hits[:5]]
    if config.get("positive_terms") or config.get("negative_terms"):
        for polarity, key in (("positive", "positive_terms"), ("negative", "negative_terms")):
            phrases = config.get(key, [])
            hits = sorted((match for phrase in phrases for match in _hits(masked, phrase)),
                          key=lambda match: (match.start(), -len(match.group())))
            selected = []
            for match in hits:
                if not selected or match.start() >= selected[-1].end():
                    selected.append(match)
            features[polarity + "_hits"] = len(selected)
            terms += [{"term": match.group().casefold(), "polarity": polarity, "text": text[match.start():match.end()], "start": match.start(), "end": match.end()} for match in selected[:10]]
        pos_hits, neg_hits = features["positive_hits"], features["negative_hits"]
        features["polarity_spread"] = pos_hits - neg_hits
        features["net_polarity"] = (pos_hits - neg_hits) / (pos_hits + neg_hits + 1.0)
    dates = [{"id": digest({"document_id": document["id"], "start": match.start(), "end": match.end(), "text": match.group()})[:32],
              "kind": match.lastgroup, "text": text[match.start():match.end()], "start": match.start(), "end": match.end()} for match in _DATES.finditer(masked)]
    hint_mask = list(masked)
    for start, end in [(item["start"], item["end"]) for item in dates]:
        analysis[start:end] = " " * (end - start)
        hint_mask[start:end] = " " * (end - start)
    hints = [word.casefold().replace("’", "'") for word in _WORDS.findall("".join(hint_mask))]
    features["negation_count"] = sum(word in _NEGATION for word in hints)
    features["forecast_count"] = sum(word in _FORECAST for word in hints)
    analysis = "".join(analysis)
    sentence_bounds = [0, *[match.end() for match in re.finditer(r"[.!?]\s+", masked)], len(text)]
    candidates = []
    skipped = 0
    for match in _number_matches(analysis):
        captures = [match.span(name) for name in match.groupdict() if match.group(name) is not None]
        start, end = min(span[0] for span in captures), max(span[1] for span in captures)
        if (start > 1 and text[start-1] == "," and text[start-2].isdigit()) or (end + 1 < len(text) and text[end] == "," and text[end+1].isdigit()):
            continue
        a_mag, b_mag = match.group("amagnitude"), match.group("bmagnitude")
        is_range = match.group("bnumber") is not None
        try:
            first = _numeric(match.group("anumber"), a_mag or b_mag)
            second = _numeric(match.group("bnumber"), b_mag or a_mag) if is_range else None
        except ValueError:
            skipped += 1
            continue
        currencies = [value for value in (match.group("acurrency"), match.group("acurrency_end"), match.group("bcurrency"), match.group("bcurrency_end")) if value]
        accounting = bool(currencies and text[:start].rstrip().endswith("(") and text[end:].lstrip().startswith(")"))
        if accounting:
            first = -abs(first)
            second = -abs(second) if second is not None else None
            start = len(text[:start].rstrip()) - 1
            end += len(text[end:]) - len(text[end:].lstrip()) + 1
        normalized = {_CURRENCIES.get(value.upper(), value.upper()) for value in currencies}
        currency = next(iter(normalized)) if len(normalized) == 1 else None
        if currency in {"$", "¥"}:
            currency = None
        raw_units = [value for value in (match.group("aunit"), match.group("bunit")) if value]
        normalized_units = [re.sub(r"\s+", " ", value.lower()) for value in raw_units]
        percent = any(value in {"%", "percent", "per cent"} for value in normalized_units)
        basis = any(value in {"bp", "bps"} or value.startswith("basis") for value in normalized_units)
        unit = "percent" if percent and not basis and not currencies else "basis_points" if basis and not percent and not currencies else currency or "currency_unresolved" if currencies else "number"
        context_start, context_end = max(0, start - 160), min(len(text), end + 160)
        sentence_start = sentence_bounds[max(0, bisect_right(sentence_bounds, start) - 1)]
        sentence_end = sentence_bounds[min(len(sentence_bounds) - 1, bisect_right(sentence_bounds, end))]
        sentence = text[max(sentence_start, start - 300):min(sentence_end, end + 300)]
        context = text[context_start:context_end]
        context_words = {word.casefold().replace("’", "'") for word in _WORDS.findall(_DATES.sub(lambda m: " " * len(m.group()), _masked(context)))}
        date_mentions = [item for item in dates if item["end"] > context_start and item["start"] < context_end][:32]
        entity_mentions = [item for item in companies if item["end"] > context_start and item["start"] < context_end]
        if len(candidates) >= MAX_CANDIDATES:
            raise ValueError("A document exceeds 10,000 numeric candidates; narrow its text")
        candidates.append({"id": digest({"document_id": document["id"], "start": start, "end": end, "text": text[start:end]})[:32],
            "document_id": document["id"], "document_sha256": document["document_sha256"], "start": start, "end": end,
            "matched_text": text[start:end], "sentence": sentence, "context": context, "value": None if is_range else first,
            "low": min(first, second) if is_range else None, "high": max(first, second) if is_range else None,
            "raw_unit": " ".join(currencies + [value for value in (a_mag, b_mag) if value] + raw_units), "unit_hint": unit,
            "currency": currency, "magnitude": a_mag or b_mag, "percent": percent, "basis_points": basis, "is_range": is_range, "accounting_negative": accounting,
            "negation_hint": bool(context_words & _NEGATION), "forecast_hint": bool(context_words & _FORECAST),
            "entity_mentions": entity_mentions, "date_mentions": date_mentions, "event_time": document["event_time"], "available_at": document["available_at"]})
    features["number_count"] = len(candidates)
    return {**document, "features": features, "company_mentions": companies, "term_mentions": terms, "date_mentions": dates[:32]}, candidates, skipped


def _preview_records(documents):
    return [{"document_id": doc["id"], "document_sha256": doc["document_sha256"], "parent_dataset_id": doc["parent_dataset_id"],
             "source_id": doc["source_id"], "event_time": doc["event_time"], "available_at": doc["available_at"],
             "retrieved_at": doc["retrieved_at"], "known_from": doc["known_from"], **doc["features"]} for doc in documents]


def preview(store, body):
    config = _config(body)
    documents, parents = _documents(store, config)
    extracted, candidates, skipped = [], [], 0
    for document in documents:
        result, numbers, omitted = _extract(document, config)
        if len(candidates) + len(numbers) > MAX_CANDIDATES:
            raise ValueError("Text preview exceeds 10,000 numeric candidates; narrow its input datasets")
        extracted.append(result)
        candidates.extend(numbers)
        skipped += omitted
    code = Path(__file__).read_bytes()
    if hashlib.sha256(code).hexdigest() != _CODE_HASH:
        raise RuntimeError("Text extraction implementation changed; restart before creating a preview")
    receipt = {"schema": SCHEMA, "id": uuid.uuid4().hex, "created_at": utcnow(), "config": config, "parents": parents,
               "documents": extracted, "candidates": candidates, "feature_definitions": _definitions(config), "code_sha256": _CODE_HASH,
               "code_blob_hash": store.blob({"source_base64": base64.b64encode(code).decode("ascii")}),
               "warnings": ["Deterministic lexical and numeric evidence, not sentiment, entity ownership, accounting interpretation or predictive validity.",
                            "Currency symbols, magnitudes, ranges, negation and forecasts require review; a nearby company/date is evidence, not an automatic assignment.",
                            "Source event/publication clocks remain unchanged; unknown publication is not replaced by extraction time.",
                            str(skipped) + " numeric tokens were outside supported finite bounds."]}
    receipt["preview_hash"] = digest(receipt)
    records = _preview_records(extracted)
    metadata = store.save_dataset({"source_id": SOURCE_ID, "records": records, "raw": {"preview": receipt}, "fetched_at": receipt["created_at"],
        "simulated": any(parent["simulated"] for parent in parents), "warnings": receipt["warnings"],
        "provenance": {"text_preview_hash": receipt["preview_hash"], "parents": parents, "code_sha256": _CODE_HASH}}, "Text extraction preview")
    return {"preview_id": metadata["id"], "preview_hash": receipt["preview_hash"], "dataset": metadata,
            **{key: receipt[key] for key in ("documents", "candidates", "feature_definitions", "warnings")}}


def get_preview(store, identifier):
    snapshot = store.dataset_raw(_id(identifier))
    metadata = snapshot["dataset"]
    raw = snapshot["raw"]
    receipt = raw.get("preview") if isinstance(raw, dict) else None
    if metadata["source_id"] != SOURCE_ID or not isinstance(receipt, dict) or receipt.get("schema") != SCHEMA:
        raise ValueError("Select a saved text extraction preview")
    provenance = metadata.get("provenance", {})
    if (digest({key: value for key, value in receipt.items() if key != "preview_hash"}) != receipt.get("preview_hash")
            or provenance.get("text_preview_hash") != receipt["preview_hash"] or provenance.get("parents") != receipt["parents"]
            or provenance.get("code_sha256") != receipt["code_sha256"] or digest(_preview_records(receipt["documents"])) != metadata["records_hash"]):
        raise RuntimeError("Text preview integrity failure")
    code = store.read_blob(receipt["code_blob_hash"])
    try:
        if hashlib.sha256(base64.b64decode(code["source_base64"], validate=True)).hexdigest() != receipt["code_sha256"]:
            raise ValueError()
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError("Text extraction code evidence integrity failure") from error
    documents, parents = _documents(store, receipt["config"])
    if parents != receipt["parents"] or len(documents) != len(receipt["documents"]):
        raise RuntimeError("Text preview parent identity changed")
    for source, saved in zip(documents, receipt["documents"]):
        if any(saved.get(key) != value for key, value in source.items()):
            raise RuntimeError("Text preview document identity changed")
    return metadata, receipt


def _review_entity(document, value):
    if value is None:
        return None
    if value not in {item["entity_id"] for item in document["company_mentions"]}:
        raise ValueError("Choose an explicitly configured company with evidence in this document, or leave entity unknown")
    return value


def _date(document, value):
    if value is None:
        return None
    match = next((item for item in document["date_mentions"] if item["id"] == value), None)
    if match is None:
        raise ValueError("Period evidence must select a date/quarter mention from this document; it is never invented")
    return dict(match)


def publish(store, body):
    if not isinstance(body, dict) or set(body) - {"action", "preview_id", "preview_hash", "name", "numbers", "documents"}:
        raise ValueError("Publish reviewed numeric candidates and/or document feature keys from an exact preview")
    metadata, receipt = get_preview(store, body.get("preview_id"))
    if body.get("preview_hash") != receipt["preview_hash"]:
        raise ValueError("Review the exact saved preview hash before publishing")
    if receipt["code_sha256"] != _CODE_HASH:
        raise RuntimeError("Text extraction implementation changed; create a new preview from the frozen sources")
    # Recompute deterministic candidates before publication so a resealed preview
    # cannot replace values or character offsets while retaining its source text.
    expected_documents, expected_candidates = [], []
    for document in _documents(store, receipt["config"])[0]:
        extracted, candidates, _ = _extract(document, receipt["config"])
        expected_documents.append(extracted); expected_candidates.extend(candidates)
    if canonical(expected_documents) != canonical(receipt["documents"]) or canonical(expected_candidates) != canonical(receipt["candidates"]):
        raise RuntimeError("Text preview extraction evidence integrity failure")
    numbers, documents = body.get("numbers", []), body.get("documents", [])
    if not isinstance(numbers, list) or len(numbers) > MAX_CANDIDATES or not isinstance(documents, list) or len(documents) > MAX_DOCUMENTS or not (numbers or documents):
        raise ValueError("Explicitly review at least one numeric candidate or document feature")
    doc_lookup = {doc["id"]: doc for doc in receipt["documents"]}
    candidate_lookup = {candidate["id"]: candidate for candidate in receipt["candidates"]}
    feature_lookup = {feature["key"]: feature for feature in receipt["feature_definitions"]}
    records, seen = [], set()
    def row(document, feature, value, unit, entity, period, evidence):
        return {"document_id": document["id"], "document_sha256": document["document_sha256"], "parent_dataset_id": document["parent_dataset_id"],
                "source_id": document["source_id"], "identifier": document["identifier"], "url": document["url"], "entity_id": entity,
                "feature": feature, "value": value, "unit": unit, "period_evidence": period["text"] if period else None,
                "event_time": document["event_time"], "available_at": document["available_at"], "retrieved_at": document["retrieved_at"], "known_from": document["known_from"],
                "evidence": evidence, "review_status": "user_asserted"}
    for item in numbers:
        if not isinstance(item, dict) or set(item) - {"candidate_id", "feature_name", "unit", "entity_id", "date_mention_id", "value_choice"}:
            raise ValueError("Numeric reviews select a candidate, explicit feature name/unit and optional evidenced entity/date")
        candidate = candidate_lookup.get(item.get("candidate_id"))
        if candidate is None:
            raise ValueError("Reviewed candidate does not belong to this saved preview")
        feature = _text(item.get("feature_name"), "Reviewed feature name", 100)
        unit = _text(item.get("unit"), "Reviewed unit", 100)
        choice = item.get("value_choice", "value")
        if choice not in ({"low", "high"} if candidate["is_range"] else {"value"}):
            raise ValueError("Review a specific range bound; no midpoint or implicit conversion is inferred")
        if (candidate["id"], choice) in seen:
            raise ValueError("A candidate/value choice can be reviewed only once")
        seen.add((candidate["id"], choice))
        document = doc_lookup[candidate["document_id"]]
        entity, period = _review_entity(document, item.get("entity_id")), _date(document, item.get("date_mention_id"))
        records.append(row(document, feature, candidate[choice], unit, entity, period,
            {"candidate_id": candidate["id"], "start": candidate["start"], "end": candidate["end"], "matched_text": candidate["matched_text"],
             "value_choice": choice, "raw_unit": candidate["raw_unit"], "date_mention": period}))
    for item in documents:
        if not isinstance(item, dict) or set(item) - {"document_id", "entity_id", "feature_keys", "date_mention_id"}:
            raise ValueError("Document reviews select explicit feature keys and optional evidenced entity/date")
        document = doc_lookup.get(item.get("document_id"))
        keys = item.get("feature_keys")
        if document is None or not isinstance(keys, list) or not keys or len(keys) > len(feature_lookup) or len(set(map(str, keys))) != len(keys) or any(key not in feature_lookup for key in keys):
            raise ValueError("Select known per-document feature keys from this preview")
        entity, period = _review_entity(document, item.get("entity_id")), _date(document, item.get("date_mention_id"))
        for key in keys:
            if (document["id"], key) in seen:
                raise ValueError("A document feature can be reviewed only once")
            seen.add((document["id"], key))
            records.append(row(document, key, document["features"][key], feature_lookup[key]["unit"], entity, period, {"document_feature": key, "date_mention": period}))
    name = body.get("name", "Reviewed text features")
    _text(name, "Published dataset name", 300)
    parents = [{"id": metadata["id"], "raw_hash": metadata["raw_hash"], "records_hash": metadata["records_hash"], "metadata_hash": digest(metadata)}, *receipt["parents"]]
    return store.save_dataset({"source_id": "text_features", "records": records, "raw": {"preview_id": metadata["id"], "preview_hash": receipt["preview_hash"],
        "reviews": {"numbers": numbers, "documents": documents}}, "simulated": bool(metadata.get("simulated")), "fetched_at": utcnow(),
        "warnings": ["User-reviewed lexical/numeric features; entity, period and units remain explicit author assertions, not independently certified accounting or sentiment.",
                     "Source publication clocks are retained. Unknown publication remains unknown."],
        "provenance": {"text_preview_id": metadata["id"], "text_preview_hash": receipt["preview_hash"], "parents": parents,
                       "review_hash": digest({"numbers": numbers, "documents": documents}), "code_sha256": _CODE_HASH}}, name)


def dispatch(store, body):
    if not isinstance(body, dict):
        raise ValueError("Text features request must be an object")
    action = body.get("action")
    if action == "preview":
        return preview(store, body)
    if action == "publish":
        return publish(store, body)
    raise ValueError("Choose text feature action preview or publish")
