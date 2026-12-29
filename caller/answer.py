"""The one honest answer: which place came out best, in sentences made only from what was heard."""
import re

from . import changed, group
from .agent import NOT_ALL_KNOWN, RIVALS, Brief, Call
from .charges import THE_DEPOSIT, Charge, beside_it
from .lines import covers_text, not_total, price_text, together
from .money import rupees
from .own import as_quote


def money(brief: Brief, amount: int | None) -> str | None:
    return group.price_for_one("en-IN", brief, price_text("en-IN", amount, brief.per)) if amount is not None else None


def for_all(brief: Brief, whole: int | None) -> str | None:
    """"₹24,000 a month for all 3", when a price was asked for several."""
    return f"{price_text('en-IN', whole, 'job' if brief.per == 'piece' else brief.per).removesuffix(' in total')} for all {brief.count}" if brief.count and whole is not None else None


def covered(brief: Brief, covers) -> str:
    say = [(i.id in covers, i.say["en-IN"]) for i in brief.must_include]
    return covers_text("en-IN", [s for inside, s in say if inside], [s for inside, s in say if not inside])


def shown_answers(brief: Brief, answers: dict) -> dict:
    """'5000' for a deposit is shown as '₹5,000'."""
    amounts = {q.label for q in brief.questions if q.kind == "amount"}
    shown = {}
    for label, text in answers.items():
        text = re.sub(rf"^{re.escape(label)}(?: is|:) (?=\S)", "", text, flags=re.I)       # "electricity is separate"
        shown[label] = f"₹{rupees(int(text))}" if label in amounts and text.isdigit() and int(text) >= 100 else text
    return shown


def shown_charges(text: str | None) -> str | None:
    """'maintenance 300' is shown as 'maintenance ₹300'."""
    return text and re.sub(r"(?<![₹\d.,])(\d{2,6})(?![\d,.]*\d|\s*(?:%|per ?cent|days?|km|hours?|floors?))", lambda m: f"₹{rupees(int(m[1]))}", re.sub(r"(?i)\b(?:rs\.?|rupees)\s*(?=\d)", "", text))


def last_reply(history: list[dict], terms: list | None = None) -> dict | None:
    """The final price as we read it back, and what they said to that. `terms`: only a read-back of exactly this amount and these other charges."""
    for i in range(len(history) - 2, -1, -1):
        if history[i].get("move") == "confirm" and (not terms or history[i].get("terms") in (None, terms)):
            after = next((h for h in history[i + 1:] if h["who"] == "them" or h.get("move") != "again"), None)      # "could you repeat?" may come between
            if not after or after["who"] != "them":
                continue
            asked, reply = history[i], after
            said = asked.get("en") or asked["text"]
            return dict(asked=said[max(0, said.find("So that's")):],      # without an answer we gave first
                         said=reply["text"], en=reply.get("en"), clip=reply.get("clip"))
    return None


NOT_MENTIONED = "Not mentioned, confirm before paying"
USUAL = {"included": "Included", "extra": "Extra", "none": "Not offered", None: NOT_MENTIONED}


def row(call: Call) -> dict:
    s, b = call.summary(), call.brief
    asked = [q for q in s["unanswered"] if q]
    f, amount = s["facts"], s["amount"]
    clear = s["clear"] and f["available"] is True and b.ask_price
    told = lambda n: not_total("en-IN", money(b, n)) if n is not None and s["separate"] else money(b, n)
    suits = b.ask_price or not (main := _main_question(b)) or f["answers"].get(main.label, "").lower().startswith("yes")
    return dict(suits=suits, place=s["place"], outcome=s["outcome"], available=f["available"], instead=f["instead"], amount=amount if clear else None,
                amount_text=told(amount) + " (rounded)" * call.uneven if clear else None, first_amount=s["first_amount"], first_text=told(s["first_amount"]),
                came_down=bool(clear and s["first_amount"] and amount + s["extra"] < s["first_amount"]), total_text=told(amount + s["extra"]) if clear else None, count=b.count, for_all_text=for_all(b, call.for_all(amount + s["extra"])) if clear and b.count else None, covers=s["covers"], covers_text=covered(b, s["covers"]) if clear else "",
                covers_all=s["covers_all"], clear=clear, firm=s["firm"], other_charges=shown_charges(f["other_charges"]), answers=f["answers"] if b.find_out else shown_answers(b, f["answers"]),
                extra_text=s["extra_text"] if clear else "", not_counted=[shown_charges(x) for x in s["not_counted"]] if clear else [], charges_clear=s["charges_clear"], separate=[x | dict(text=shown_charges(x["text"])) for x in s["separate"]] if clear else [],
                to_compare=(amount + s["extra"]) if clear else None, trust=s["trust"], quote=s["quote"] if clear else None, reply=last_reply(s["history"], [amount, f["other_charges"]]) if clear else None, news=s["news"], learned=s["learned"], asked_you=asked,
                usual=[dict(label=k, state=v, text=USUAL[v]) for k, v in f["usual"].items()], changed=changes(call), moments=f.get("moments") or {}, raised_from=f["raised_from"] if clear else None, went_up_from=told(f["raised_from"]) if clear and f["raised_from"] else None)


def changes(call: Call) -> list[dict]:
    """What they said one way first and another way later: both, with the number of the line each was said in.
    `r_before`, `r_after`: the round of calls, filled in when the round is kept."""
    if call.brief.find_out:
        return call.facts.changed
    f, b, now = call.facts, call.brief, changed.told(call.facts, call.brief)
    out = []
    for c in f.changed:
        if c["key"] == "price":
            text = dict(what="Price", before=money(b, c["was"][0]), after=money(b, c["now"]))
        else:
            after = tuple(c["now"]) if c.get("same_turn") else now[c["key"]]
            text = changed.shown(c["key"], b, tuple(tuple(x) if isinstance(x, list) else x for x in c["was"]), after)
        out.append(text | {k: c[k] for k in ("n_before", "n_after", "r_before", "r_after")})
    return out


def not_mentioned(brief: Brief, r: dict) -> list[str]:
    """Everything the user may still have to pay for that the place said nothing about."""
    out = [u["label"].lower() for u in r.get("usual", []) if not u["state"]] + [q.label.lower() for q in brief.questions if q.kind == "amount" and q.label not in r["answers"]]
    return out + ["other charges"] * (r["other_charges"] is None)


_NUM_WORD = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_PERIOD_MONTHS = re.compile(r"\b(?:for\s+)?(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+months?\b|(\d{1,2})\s*महीन[ेों]|(\d{1,2})\s*నెల(?:లు|ల|కి)?", re.I)
_PERIOD_YEARS = re.compile(r"\b(?:for\s+)?(\d{1,2}|a|one|two|three)\s+years?\b|\b(?:yearly|annual(?:ly)?)\b|(एक|\d{1,2})\s*साल|(ఒక|\d{1,2})\s*సంవత్సర", re.I)
_FEE_QUESTION = re.compile(r"\b(?:joining|registration|admission|brokerage|membership|setup|installation)\b|\b(?:one[- ]?time|non[- ]?refundable)\s+(?:fee|charge)\b", re.I)
_REFUNDABLE = re.compile(r"\brefundable\b|वापस|రిఫండబుల్", re.I)
_NON_REFUNDABLE = re.compile(r"\bnon[- ]?refundable\b|वापस नहीं|నాన్[- ]?రిఫండబుల్", re.I)
_NO_FEE = re.compile(r"\b(?:no|none|zero|free|waived|nil)\b|^0$|नहीं|फ्री|మాఫీ|లేదు|ఉచిత", re.I)


def period_months(brief: Brief) -> tuple[int, str] | None:
    """If the request states a length for a monthly price (e.g. 'for 3 months', 'a year'), return (months, label)."""
    if brief.per != "month":
        return None
    text = " ".join(x for x in (brief.when_in.get("en-IN", ""), brief.want, brief.want_in.get("en-IN", ""), brief.when_in.get("hi-IN", ""), brief.when_in.get("te-IN", "")) if x)
    if m := _PERIOD_MONTHS.search(text):
        raw = (m[1] or m[2] or m[3]).lower()
        n = _NUM_WORD.get(raw) or int(raw)
        if 1 <= n <= 60:
            return n, f"{n} month" if n == 1 else f"{n} months"
    if m := _PERIOD_YEARS.search(text):
        raw = (m[1] or m[2] or m[3] or "1").lower()
        if raw in ("एक", "ఒక"):
            n = 1
        else:
            n = _NUM_WORD.get(raw) or int(raw)
        if 1 <= n <= 5:
            return n * 12, "1 year" if n == 1 else f"{n} years"
    return None


def _is_deposit_item(name: str, text: str = "") -> bool:
    if _NON_REFUNDABLE.search(f"{name} {text}"):
        return False
    return bool(THE_DEPOSIT.fullmatch(name) or (_REFUNDABLE.search(f"{name} {text}") and "deposit" in f"{name} {text}".lower()))


def deposit_text(brief: Brief, r: dict) -> str | None:
    """Refundable deposit shown apart, never counted as cost."""
    for x in r.get("separate") or ():
        if _is_deposit_item(x.get("name", ""), x.get("text", "")):
            return x.get("text") or (f"₹{rupees(x['amount'])}" if x.get("amount") else x.get("name"))
    for q in brief.questions:
        if _is_deposit_item(q.label):
            ans = (r.get("answers") or {}).get(q.label)
            if ans and not _NO_FEE.search(ans):
                return ans
    return None


def one_time_fees(brief: Brief, r: dict) -> tuple[list[dict], list[str]]:
    """Return (known non-refundable one-time fees, missing fee descriptions)."""
    fees: list[dict] = []
    missing: list[str] = []
    if r.get("charges_clear") is False:
        missing.append("extra charge amount unclear")
    for x in r.get("separate") or ():
        name = (x.get("name") or "").strip()
        if _is_deposit_item(name, x.get("text", "")) or x.get("per") in ("meter", "if"):
            continue
        if x.get("per") == "once":
            if x.get("amount") is not None:
                fees.append(dict(name=name or "one-time fee", amount=x["amount"]))
            else:
                missing.append(name or "one-time fee")
        elif x.get("per") == "unclear":
            missing.append(name or "extra charge")
    # Check if the brief asked about a joining/registration fee and this place didn't answer it
    fee_names_seen = {f["name"].lower() for f in fees}
    for q in brief.questions:
        if not _FEE_QUESTION.search(f"{q.label} {q.ask.get('en-IN', '')}"):
            continue
        if _is_deposit_item(q.label):
            continue
        label_low = q.label.lower()
        if any(label_low in s or s in label_low for s in fee_names_seen):
            continue
        ans = (r.get("answers") or {}).get(q.label)
        if not ans:
            if (r.get("other_charges") or "").lower() != "none":
                missing.append(label_low)
        elif _NO_FEE.search(ans):
            continue
        elif not any(label_low in s or s in label_low for s in fee_names_seen):
            nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", ans)]
            if len(nums) == 1 and nums[0] > 0:
                fees.append(dict(name=label_low, amount=nums[0]))
            else:
                missing.append(label_low)
    return fees, list(dict.fromkeys(missing))


def period_ranking(brief: Brief, rows: list[dict]) -> dict | None:
    """Compute true cost over `period_months(brief)` when all compared places have known one-time non-refundable fees."""
    period = period_months(brief)
    if not period:
        return None
    months, label = period
    compared = [r for r in rows if r.get("available") and r.get("clear") and r.get("covers_all") and r.get("firm") and r.get("to_compare") is not None]
    if not compared:
        return None
    costs: dict[str, dict] = {}
    missing: list[str] = []
    for r in compared:
        fees, miss = one_time_fees(brief, r)
        if miss:
            missing.append(f"{r['place']['name']} ({', '.join(miss)})")
            continue
        monthly = r["to_compare"]
        fee_sum = sum(f["amount"] for f in fees)
        costs[r["place"]["id"]] = dict(
            months=months,
            label=label,
            monthly=monthly,
            fees=fees,
            fee_names=[f["name"].lower() for f in fees],
            fee_total=fee_sum,
            total=monthly * months + fee_sum,
            deposit=deposit_text(brief, r),
        )
    ranked = not missing and len(costs) == len(compared)
    return dict(months=months, label=label, costs=costs, missing=missing, ranked=ranked)


def sort_rows(brief: Brief | None, rows: list[dict]) -> list[dict]:
    """Rank rows by true cost over the stated period when every compared place's one-time fees are known; else today's rank."""
    base = sorted(rows, key=rank)
    if not brief:
        return base
    info = period_ranking(brief, base)
    if not info or not info["ranked"]:
        return base
    costs = info["costs"]

    def key(r: dict) -> tuple:
        pc = costs.get(r["place"]["id"])
        if pc is not None:
            return (0, pc["total"], (r["other_charges"] or "").lower() != "none")
        return (1, rank(r))

    return sorted(base, key=key)


def rank(r: dict) -> tuple:
    """Best first: a clear price for everything asked, that they said yes to, then the lowest once named extras are added.
    At the same price, a place with nothing else to pay comes first."""
    return (r["available"] is not True, not r.get("suits", True), not r["clear"], not r["covers_all"], not r["firm"], r.get("outcome") != NOT_ALL_KNOWN, not r.get("charges_clear", True), r["to_compare"] or 0, (r["other_charges"] or "").lower() != "none")


def _main_question(brief: Brief):
    """When price does not matter, the first yes or no question is what the user wants to know."""
    return next((q for q in brief.questions if q.kind == "yes_no"), None)


def _names(rows: list[dict]) -> str:
    names = [r["place"]["name"] for r in rows]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def beside(r: dict) -> str:
    """What this place's price leaves out, with the amounts they named: "electricity, by use; joining fee ₹1,000 one time"."""
    return "; ".join(r.get("not_counted") or ())


def with_separate(text: str, r: dict) -> str:
    """"₹7,000 a month, electricity separate"."""
    return beside_it(text, [Charge(x["name"], x["amount"], x["per"]) for x in r["separate"]], "en-IN") if r.get("separate") else text


def why_not_lower(brief: Brief, best: dict, rows: list[dict]) -> str | None:
    """One plain line when a lower price than the answer was heard, at another place or this one, with the true reason."""
    top = best.get("to_compare")
    if top is None:
        return None
    found = []
    if best.get("went_up_from") and best.get("raised_from") and best["raised_from"] < top:
        found.append((best["raised_from"], f"{best['place']['name']} first said ₹{rupees(best['raised_from'])}, but it went up. It is now ₹{rupees(top)}."))
    elif best.get("extra_text") and best.get("amount") and best["amount"] < top:
        found.append((best["amount"], f"{best['place']['name']} said ₹{rupees(best['amount'])}, but it comes to ₹{rupees(top)} with {best['extra_text']} extra."))
    for r in rows:
        if r is best:
            continue
        name, low = r["place"]["name"], r.get("to_compare")
        if low is not None and low < top:
            price = f"₹{rupees(low)}"
            if not r.get("suits", True):
                found.append((low, f"{name} said {price}, but said no to what you asked."))
            elif not r["covers_all"]:
                missing = [i.say["en-IN"] for i in brief.must_include if i.id not in (r.get("covers") or ())]
                found.append((low, f"{name} said {price}, but without {together('en-IN', missing)}." if missing else f"{name} said {price}, but not for everything you asked for."))
            elif not r["firm"]:
                if r.get("outcome") == "they hung up":
                    found.append((low, f"{name} said {price} but hung up before confirming it."))
                elif r.get("outcome") == NOT_ALL_KNOWN:
                    found.append((low, f"{name} said {price}, but not everything is counted."))
                else:
                    found.append((low, f"{name} said {price} but didn't confirm it."))
            elif not r.get("charges_clear", True):
                found.append((low, f"{name} said {price}, plus an extra charge with no amount."))
        elif low is not None and low >= top:
            if r.get("amount") is not None and r["amount"] < top:
                extra = f"{r['extra_text']} extra" if r.get("extra_text") else "extra charges"
                found.append((r["amount"], f"{name} said ₹{rupees(r['amount'])}, but it comes to ₹{rupees(low)} with {extra}."))
            elif r.get("first_amount") is not None and r["first_amount"] < top and r.get("went_up_from"):
                found.append((r["first_amount"], f"{name} first said ₹{rupees(r['first_amount'])}, but it went up. It is now ₹{rupees(low)}."))
        elif low is None and r.get("first_amount") is not None and r["first_amount"] < top:
            first = f"₹{rupees(r['first_amount'])}"
            if r.get("available") is False:
                found.append((r["first_amount"], f"{name} said {first}, then said they can't do it."))
            else:
                found.append((r["first_amount"], f"{name} said {first}, but didn't give a clear final price."))
    return min(found, key=lambda x: x[0])[1] if found else None


def answer(brief: Brief, rows: list[dict]) -> dict:
    """title and detail for the top of the page. rows must be ranked."""
    if brief.find_out:
        return dict(title="School fees", detail="Practice schools are AI. Fees are made up.", place=None)
    can, total = [r for r in rows if r["available"]], len(rows)
    clear = [r for r in can if r["clear"]]
    if not can:
        later = [f"{r['place']['name']} offered {r['instead']}." for r in rows if r["instead"]]
        heard = [r for r in rows if r["available"] is False]
        if rows and all(r.get("outcome") == "the app was closed during this call" for r in rows):
            return dict(title="The app closed during these calls.", detail="Start a new search to try again.", place=None)
        title = "None of them can do it." if len(heard) == total else "No one said yes this time."
        return dict(title=title, detail=" ".join(later), place=None)
    if not brief.ask_price:
        if not brief.questions:
            return dict(title=f"{_names(can)} said yes.", detail=f"{len(can)} of {total} said they can.", place=can[0]["place"]["id"])
        main = _main_question(brief) or brief.questions[0]
        good = [r for r in can if r.get("suits", True) and r["answers"].get(main.label)]
        said = [f"{r['place']['name']}: {r['answers'].get(main.label, 'did not say').rstrip('.')}." for r in can]
        title = "No one said yes." if not good else f"{_names(good)} said yes." if main.kind == "yes_no" else f"{_names(good)} answered."
        return dict(title=title, detail=" ".join([main.ask["en-IN"], *said]), place=good[0]["place"]["id"] if good else None)
    if not clear:
        if all(r.get("outcome") == "you stopped this call" for r in can):
            return dict(title="You stopped the calls before getting a price.", detail=f"{_names(can)} can do it.", place=None)
        if all(r.get("outcome") == "the app was closed during this call" for r in can):
            return dict(title="The app closed before getting a price.", detail=f"{_names(can)} can do it.", place=None)
        return dict(title="No one gave a clear price this time.", detail=f"{_names(can)} can do it, but there is no price from the call.", place=None)
    pinfo = period_ranking(brief, rows)
    if pinfo and pinfo["ranked"]:
        clear = sorted(clear, key=lambda r: (0, pinfo["costs"][r["place"]["id"]]["total"]) if r["place"]["id"] in pinfo["costs"] else (1, r["to_compare"] or 0))
    best = clear[0]
    name, detail = best["place"]["name"], []
    more = f"{best['extra_text']} extra" if best.get("extra_text") else ""
    if not best.get("charges_clear", True):
        more += (" and an" if more else "an") + " extra charge, amount unclear"
    price = f"{best['amount_text']}{', ' + best['covers_text'] if best['covers_text'] else ''}{f', plus {more}' if more else ''}"
    named = best["amount_text"] + (f" plus {more}" if more else "")
    best_pc = pinfo["costs"].get(best["place"]["id"]) if pinfo and pinfo["ranked"] else None
    if best["firm"] and best_pc:
        fee_clause = f", with the {together('en-IN', best_pc['fee_names'])}" if best_pc["fee_names"] else ""
        title = f"{name}: ₹{rupees(best_pc['total'])} for {best_pc['label']}{fee_clause}"
        fee_parts = " + ".join(f"₹{rupees(f['amount'])} {f['name']}" for f in best_pc["fees"])
        breakdown = f"₹{rupees(best_pc['monthly'])} a month for {best_pc['label']}" + (f" + {fee_parts}" if fee_parts else "")
        detail.append(f"That is {breakdown}, agreed when read back.")
        if best_pc.get("deposit"):
            detail.append(f"Refundable deposit (not counted): {best_pc['deposit']}.")
        for r in clear[1:]:
            if rpc := pinfo["costs"].get(r["place"]["id"]):
                rfee = " + ".join(f"₹{rupees(f['amount'])} {f['name']}" for f in rpc["fees"])
                detail.append(f"{r['place']['name']} is ₹{rupees(rpc['total'])} for {rpc['label']} (₹{rupees(rpc['monthly'])} a month" + (f" + {rfee}" if rfee else "") + ").")
    elif best["firm"]:
        title = f"{name}: {with_separate(named, best)}"
        detail.append(f"They said yes to {price}, when it was read back." + f" Not in that amount: {beside(best)}." * bool(beside(best)))
        if pinfo and pinfo["missing"]:
            detail.append(f"Could not compare {pinfo['label']} total: missing {', '.join(pinfo['missing'])}.")
    elif best.get("outcome") == NOT_ALL_KNOWN:
        title = f"{name}: {with_separate(named, best)}, but not everything is counted"
        detail.append(f"They said yes to {price}, when it was read back. Not in that amount: {beside(best)}. So the full total is not known.")
    else:
        title = f"No one promised a price. The lowest named was {with_separate(named, best)}, at {name}"
        detail.append(f"That is {price}." + f" Not in that amount: {beside(best)}." * bool(beside(best)))
    if best.get("for_all_text"):
        detail.append(f"That is {best['for_all_text']}{', with the extra' if best.get('extra_text') else ''}.")
    if best["came_down"]:
        detail.append(f"They first asked {best['first_text']}{', with the extra' if best.get('extra_text') else ''}.")
    if best.get("went_up_from"):
        detail.append(f"It went up during the call: they had said {best['went_up_from']} in all.")
    for c in best.get("changed") or ():
        if c["what"] != "Price":
            detail.append(f"{c['what']} changed: first {c['before']}, later {c['after']}.")
    if best["other_charges"] and best["other_charges"].lower() != "none":
        detail.append(f"Extra: {best['other_charges']}.")
    if missing := not_mentioned(brief, best):
        detail.append(f"{NOT_MENTIONED}: {', '.join(missing)}.")
    if (own := as_quote(brief)) and set(own.covers) == set(best["covers"]) and best.get("charges_clear", True):
        less = own.amount - best["to_compare"]
        detail.append(f"The quote you already have is {money(brief, own.amount)}. Check if it also leaves out what is separate here." if best.get("separate") else "That is the same as the quote you already have." if not less else f"That is ₹{rupees(less)} less than the quote you already have." if less > 0 else f"The quote you already have, {money(brief, own.amount)}, is lower.")
    for r in clear[1:]:
        if best["firm"] and r["firm"] and r["amount"] == best["amount"] and r["covers"] == best["covers"] and (r["other_charges"] or "").lower() not in ("", "none"):
            detail.append(f"{r['place']['name']} agreed to the same price, but with this extra: {r['other_charges']}.")
    other = next((r for r in clear[1:] if r["firm"] and r.get("covers") == best.get("covers") and beside(r) != beside(best)), None)
    if best["firm"] and other and not best_pc:                  # a lower price may leave out more
        power = any(x["per"] == "meter" for x in best.get("separate") or ()) and any(u["state"] == "included" and u["label"] == "Electricity" for u in other["usual"])
        other_price = f"{other['amount_text']} plus {other['extra_text']} extra" if other.get("extra_text") else other["total_text"]
        detail.append(f"{other['place']['name']} agreed to {other_price}" + (f", and separate there: {beside(other)}." if beside(other) else ", with electricity in it." if power else ", and named nothing separate."))
    if not best["covers_all"]:
        detail.append("No one covered everything you asked for.")
    lower = why_not_lower(brief, best, rows)
    if lower:
        detail.append(lower)
    if brief.budget and best["to_compare"] > (brief.limit or brief.budget):
        # the limit itself is private, and this text can be copied and sent
        detail.append("That is over your upper limit." if brief.limit else f"That is over your budget of {money(brief, brief.budget)}.")
    return dict(title=title + ("" if title.endswith(".") else "."), detail=" ".join(detail), place=best["place"]["id"], lower=lower)


def best_moment(brief: Brief, calls: list[Call]) -> dict | None:
    """A price drop right after we named another place's real price, with both recordings.

    One that ended in a yes is shown before one that did not; then the biggest."""
    found = []
    for call in calls:
        for i, h in enumerate(call.history):
            if h.get("move") not in RIVALS or i + 1 >= len(call.history):
                continue
            rival, reply, quotes = h["rival"], call.history[i + 1], [q for q in call.board.quotes if q.place_id == call.place.id]
            before = h["ours"]
            source, english = next(((c, x.get("en")) for c in calls for x in c.history if x.get("clip") and x["clip"] == rival["clip"]), (None, None))
            after = next((q for q in quotes if q.turn == h["turn"] + 1), None)
            if after and after.amount < before and call.facts.available:
                found.append(((call.outcome == "price agreed", before - after.amount), dict(
                    rival=dict(name=rival["name"], amount_text=with_separate(money(brief, rival["amount"]), dict(separate=rival.get("separate"))), said=rival["said"], en=english, clip=rival["clip"], other_charges=source and shown_charges(source.facts.other_charges)),
                    place=dict(name=call.place.name, before_text=money(brief, before), after_text=money(brief, after.amount), said=reply["text"], en=reply.get("en"), clip=reply.get("clip"), other_charges=shown_charges(call.facts.other_charges)),
                    line=h["text"], line_en=h.get("en"), line_clip=h.get("clip"))))
    return max(found, key=lambda x: x[0])[1] if found else None
