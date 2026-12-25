/* Statement parsing happens only in the browser.
   Nothing in this file sends statement text anywhere. */
(function (root) {
  "use strict";

  var INTERESTS = [
    { id: "climbing", label: "Climbing", keywords: ["climbing", "bouldering", "rock gym", "climb gym", "movement climbing"] },
    { id: "ramen", label: "Ramen", keywords: ["ramen", "ichiran", "ippudo", "jinya", "noodle bar"] },
    { id: "live-music", label: "Live music", keywords: ["concert", "live music", "ticketmaster", "stubhub", "bandsintown", "songkick", "music festival", "gig tickets"] },
    { id: "board-games", label: "Board games", keywords: ["board game", "boardgame", "tabletop", "meeple", "catan", "board game cafe", "board game café"] },
    { id: "books", label: "Books", keywords: ["bookstore", "bookshop", "barnes and noble", "barnes & noble", "waterstones", "kindle", "audible", "books"] },
    { id: "travel", label: "Travel", keywords: ["airline", "air lines", "airbnb", "booking.com", "expedia", "hotel", "hostel", "ryanair", "easyjet", "eurail", "delta air", "united airlines", "british airways", "lufthansa", "air france", "klm", "emirates", "qatar airways", "singapore airlines", "ana ", "jal "] },
    { id: "coffee", label: "Coffee", keywords: ["coffee", "cafe", "café", "starbucks", "blue bottle", "espresso", "roaster", "coffee shop"] },
    { id: "cycling", label: "Cycling", keywords: ["cycling", "bike shop", "bicycle", "rapha", "trek bikes", "specialized bikes", "cycle shop"] },
    { id: "running", label: "Running", keywords: ["running", "run club", "marathon", "race entry", "saucony", "brooks running", "running store"] },
    { id: "yoga", label: "Yoga", keywords: ["yoga", "corepower", "yoga studio"] },
    { id: "photography", label: "Photography", keywords: ["photography", "camera store", "adorama", "b&h photo", "film lab", "fujifilm", "photo lab"] },
    { id: "cinema", label: "Cinema", keywords: ["cinema", "movie theatre", "movie theater", "amc theatres", "odeon", "cineworld", "letterboxd", "mubi", "film festival"] },
    { id: "video-games", label: "Video games", keywords: ["steam", "playstation", "xbox", "nintendo", "epic games", "gamestop", "game stop"] },
    { id: "cooking", label: "Cooking", keywords: ["cooking", "cookware", "sur la table", "williams sonoma", "spice shop", "farmers market", "hello fresh", "hellofresh"] },
    { id: "baking", label: "Baking", keywords: ["baking", "bakery", "king arthur baking", "cake supplies", "bake shop"] },
    { id: "gardening", label: "Gardening", keywords: ["gardening", "garden centre", "garden center", "plant nursery", "seed shop", "garden shop"] },
    { id: "hiking", label: "Hiking", keywords: ["hiking", "alltrails", "national park", "trail shop", "outdoor gear", "patagonia", "rei "] },
    { id: "swimming", label: "Swimming", keywords: ["swimming", "swim club", "pool pass", "aquatic centre", "aquatic center"] },
    { id: "surfing", label: "Surfing", keywords: ["surfing", "surf shop", "surfboard", "wetsuit"] },
    { id: "skiing", label: "Skiing & snowboarding", keywords: ["skiing", "snowboard", "ski shop", "lift pass", "ikon pass", "epic pass", "ski resort"] },
    { id: "tennis", label: "Tennis", keywords: ["tennis", "racquet", "racket string"] },
    { id: "soccer", label: "Soccer", keywords: ["soccer", "premier league", "fifa", "football club tickets", "soccer store"] },
    { id: "art", label: "Art", keywords: ["art supplies", "blick art", "art shop", "painting supplies", "sketchbook", "drawing supplies"] },
    { id: "museums", label: "Museums", keywords: ["museum", "gallery exhibition", "tate modern", "moma", "met museum", "science museum"] },
    { id: "dancing", label: "Dancing", keywords: ["dance class", "dancing", "salsa class", "ballet class", "dance studio"] },
    { id: "crafts", label: "Crafts", keywords: ["knitting", "yarn", "crochet", "sewing", "craft store", "joann", "michaels"] },
    { id: "dogs", label: "Dogs", keywords: ["dog grooming", "dog supplies", "petco", "petsmart", "chewy", "barkbox", "dog park"] },
    { id: "camping", label: "Camping", keywords: ["camping", "campground", "campsite", "tent shop", "koa "] },
    { id: "fishing", label: "Fishing", keywords: ["fishing", "tackle shop", "bait shop"] },
    { id: "theatre", label: "Theatre", keywords: ["theatre tickets", "theater tickets", "broadway", "musical tickets", "opera tickets", "ballet tickets", "national theatre"] }
  ];

  /* Purchases hinting at these topics are ignored completely. */
  var SENSITIVE = [
    "pharmacy", "hospital", "clinic", "doctor", "dentist", "therapy",
    "medical", "health insurance", "church", "mosque", "synagogue",
    "temple donation", "religious", "political", "campaign donation",
    "party donation", "liquor", "wine shop", "beer store", "brewery",
    "alcohol", "casino", "betting", "lottery", "gambling", "onlyfans",
    "adult store", "porn", "strip club", "cannabis", "dispensary",
    "vape", "tobacco"
  ];

  var CREDIT_LIKE = [
    "payment thank you", "card payment", "credit card payment", "autopay",
    "payment received", "refund", "reversal", "chargeback",
    "credit adjustment", "cashback", "cash back reward", "reward redemption",
    "salary", "payroll", "direct deposit", "transfer in", "deposit"
  ];
  var NON_PURCHASE = CREDIT_LIKE.concat([
    "interest charge", "finance charge", "late fee", "annual fee",
    "service fee", "foreign transaction fee", "membership fee", "bank fee",
    "balance transfer", "cash advance", "atm withdrawal", "transfer out",
    "opening balance", "closing balance", "previous balance"
  ]);

  function normalize(text) {
    return (" " + String(text || "").toLowerCase()
      .replace(/[^a-z0-9&+.' ]+/g, " ")
      .replace(/\s+/g, " ") + " ");
  }

  function containsAny(text, phrases) {
    var hay = normalize(text);
    return phrases.some(function (phrase) {
      var needle = normalize(phrase).trim();
      return hay.indexOf(" " + needle) !== -1 || hay.indexOf(needle + " ") !== -1;
    });
  }

  function interestsFor(description) {
    if (containsAny(description, SENSITIVE)) return [];
    if (containsAny(description, NON_PURCHASE)) return [];
    return INTERESTS.filter(function (interest) {
      return containsAny(description, interest.keywords);
    }).map(function (interest) { return interest.id; });
  }

  function isCreditLike(description) { return containsAny(description, CREDIT_LIKE); }
  function isNonPurchase(description) {
    return containsAny(description, NON_PURCHASE) || containsAny(description, SENSITIVE);
  }

  /* Parse US (1,234.56), European (1.234,56 / 12,50), accounting ((12.00))
     and trailing-minus amounts. Returns null when not a number. */
  function parseAmount(raw) {
    if (raw === null || raw === undefined) return null;
    var text = String(raw).trim();
    if (!text) return null;
    var negative = false;
    if (/^\(.*\)$/.test(text)) { negative = true; text = text.slice(1, -1); }
    if (/-$/.test(text)) { negative = true; text = text.slice(0, -1); }
    text = text.replace(/(usd|eur|gbp|jpy|cad|aud|chf|[$€£¥])/gi, "")
      .replace(/[\s\u00a0\u202f']/g, "").trim();
    if (/^[+-]/.test(text)) {
      if (text[0] === "-") negative = true;
      text = text.slice(1);
    }
    if (!/^[0-9][0-9.,]*$/.test(text)) return null;
    var hasDot = text.indexOf(".") !== -1;
    var hasComma = text.indexOf(",") !== -1;
    if (hasDot && hasComma) {
      if (text.lastIndexOf(",") > text.lastIndexOf(".")) {
        text = text.replace(/\./g, "").replace(",", ".");
      } else {
        text = text.replace(/,/g, "");
      }
    } else if (hasComma) {
      var parts = text.split(",");
      if (parts.length > 2 || (parts[1] && parts[1].length === 3 && parts[0].length <= 3 && Number(parts[0]) !== 0)) {
        text = text.replace(/,/g, ""); // thousands separators
      } else {
        text = text.replace(",", "."); // decimal comma
      }
    } else if (hasDot && text.split(".").length > 2) {
      text = text.replace(/\./g, "");
    }
    var value = Number(text);
    if (!isFinite(value)) return null;
    return negative ? -value : value;
  }

  function detectDelimiter(lines) {
    var candidates = [",", ";", "\t", "|"];
    var best = ",", bestScore = -1;
    candidates.forEach(function (delimiter) {
      var score = 0;
      lines.slice(0, 12).forEach(function (line) {
        score += line.split(delimiter).length - 1;
      });
      if (score > bestScore) { bestScore = score; best = delimiter; }
    });
    return best;
  }

  function parseDelimited(text) {
    var lines = String(text).replace(/\r\n?/g, "\n").split("\n")
      .filter(function (line) { return line.trim().length > 0; });
    if (!lines.length) return [];
    var delimiter = detectDelimiter(lines);
    var rows = [], row = [], field = "", quoted = false;
    var joined = lines.join("\n");
    for (var i = 0; i < joined.length; i++) {
      var ch = joined[i];
      if (quoted) {
        if (ch === '"') {
          if (joined[i + 1] === '"') { field += '"'; i++; }
          else quoted = false;
        } else field += ch;
      } else if (ch === '"') {
        quoted = true;
      } else if (ch === delimiter) {
        row.push(field.trim()); field = "";
      } else if (ch === "\n") {
        row.push(field.trim()); field = "";
        if (row.some(function (cell) { return cell !== ""; })) rows.push(row);
        row = [];
      } else field += ch;
    }
    row.push(field.trim());
    if (row.some(function (cell) { return cell !== ""; })) rows.push(row);
    return rows;
  }

  var HEADER_WORDS = {
    description: ["description", "details", "merchant", "payee", "name", "memo", "narrative", "transaction", "particulars", "reference", "buchungstext", "libelle", "concepto", "omschrijving"],
    amount: ["amount", "value", "total", "betrag", "montant", "importe", "bedrag"],
    debit: ["debit", "withdrawal", "money out", "paid out", "charge", "soll", "debit amount"],
    credit: ["credit", "deposit", "money in", "paid in", "payment", "haben", "credit amount"],
    date: ["date", "posted", "transaction date", "posting date", "datum"]
  };

  function headerIndex(cells, words) {
    for (var i = 0; i < cells.length; i++) {
      var cell = cells[i].toLowerCase().trim();
      if (words.indexOf(cell) !== -1) return i;
    }
    for (var j = 0; j < cells.length; j++) {
      var value = cells[j].toLowerCase().trim();
      if (words.some(function (word) { return value.indexOf(word) !== -1; })) return j;
    }
    return -1;
  }

  function looksLikeDate(text) {
    return /^(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))/i
      .test(String(text || "").trim());
  }

  function rowsToTransactions(rows) {
    if (!rows.length) return [];
    var first = rows[0];
    var descIdx = headerIndex(first, HEADER_WORDS.description);
    var amountIdx = headerIndex(first, HEADER_WORDS.amount);
    var debitIdx = headerIndex(first, HEADER_WORDS.debit);
    var creditIdx = headerIndex(first, HEADER_WORDS.credit);
    var hasHeader = descIdx !== -1 && (amountIdx !== -1 || debitIdx !== -1 || creditIdx !== -1);
    var dataRows = hasHeader ? rows.slice(1) : rows;

    if (!hasHeader) {
      /* Infer columns: description is the most text-like column; amounts are
         the numeric columns. Two partly-empty numeric columns mean separate
         debit/credit; a third always-filled one is usually a balance. */
      var width = Math.max.apply(null, dataRows.map(function (r) { return r.length; }));
      var numericScore = [], textScore = [];
      for (var c = 0; c < width; c++) {
        var numeric = 0, texty = 0, filled = 0;
        dataRows.forEach(function (r) {
          var cell = r[c] || "";
          if (!cell) return;
          filled++;
          if (parseAmount(cell) !== null && !looksLikeDate(cell)) numeric++;
          else if (/[a-zA-Z]{3,}/.test(cell) && !looksLikeDate(cell)) texty += cell.length;
        });
        numericScore.push(filled ? numeric / filled : 0);
        textScore.push(texty);
      }
      descIdx = textScore.indexOf(Math.max.apply(null, textScore));
      var numericCols = [];
      numericScore.forEach(function (score, idx) {
        if (score >= 0.6 && idx !== descIdx) numericCols.push(idx);
      });
      if (!numericCols.length) return [];
      if (numericCols.length >= 2) {
        var firstTwo = numericCols.slice(0, 2);
        var partlyEmpty = firstTwo.some(function (idx) {
          return dataRows.some(function (r) { return !(r[idx] || "").trim(); });
        });
        if (partlyEmpty) { debitIdx = firstTwo[0]; creditIdx = firstTwo[1]; }
        else amountIdx = numericCols[0];
      } else {
        amountIdx = numericCols[0];
      }
    }

    var raw = [];
    dataRows.forEach(function (r) {
      var description = (r[descIdx] || "").trim();
      if (!description) return;
      if (debitIdx !== -1 || creditIdx !== -1) {
        var debit = debitIdx !== -1 ? parseAmount(r[debitIdx]) : null;
        var credit = creditIdx !== -1 ? parseAmount(r[creditIdx]) : null;
        if (debit !== null && debit !== 0) {
          raw.push({ description: description, amount: Math.abs(debit), purchase: true });
        } else if (credit !== null && credit !== 0) {
          raw.push({ description: description, amount: Math.abs(credit), purchase: false });
        }
      } else {
        var amount = parseAmount(r[amountIdx]);
        if (amount !== null && amount !== 0) {
          raw.push({ description: description, amount: amount, purchase: null });
        }
      }
    });

    /* Single amount column: purchases may be positive or negative.
       Payments/refunds point the other way; otherwise purchases are the
       majority sign. */
    var undecided = raw.filter(function (t) { return t.purchase === null; });
    if (undecided.length) {
      var creditSigns = undecided.filter(function (t) { return isCreditLike(t.description); });
      var purchaseSign;
      if (creditSigns.length) {
        var creditPositive = creditSigns.filter(function (t) { return t.amount > 0; }).length;
        purchaseSign = creditPositive * 2 >= creditSigns.length ? -1 : 1;
      } else {
        var positive = undecided.filter(function (t) { return t.amount > 0; }).length;
        purchaseSign = positive * 2 >= undecided.length ? 1 : -1;
      }
      undecided.forEach(function (t) {
        t.purchase = (t.amount > 0 ? 1 : -1) === purchaseSign;
        t.amount = Math.abs(t.amount);
      });
    }
    return raw.filter(function (t) { return t.purchase && !isNonPurchase(t.description); });
  }

  function parseOfx(text) {
    var transactions = [];
    var blocks = String(text).split(/<STMTTRN>/i).slice(1);
    blocks.forEach(function (block) {
      function field(name) {
        var match = block.match(new RegExp("<" + name + ">([^<\\r\\n]+)", "i"));
        return match ? match[1].trim() : "";
      }
      var type = field("TRNTYPE").toUpperCase();
      var amount = parseAmount(field("TRNAMT"));
      var description = [field("NAME"), field("MEMO")].filter(Boolean).join(" ");
      if (!description || amount === null || amount === 0) return;
      if (["CREDIT", "DEP", "DIRECTDEP", "INT", "DIV"].indexOf(type) !== -1) return;
      if (isNonPurchase(description)) return;
      /* In OFX, money out is normally negative; POS/DEBIT types confirm it. */
      var purchase = amount < 0 || ["DEBIT", "POS", "CHECK", "PAYMENT", "FEE"].indexOf(type) !== -1;
      if (type === "FEE") return;
      if (purchase) transactions.push({ description: description, amount: Math.abs(amount), purchase: true });
    });
    return transactions;
  }

  function parsePdfText(text) {
    /* Lines from a PDF statement: description plus an amount, usually last.
       Dates and running balances are stripped where they can be spotted. */
    var raw = [];
    String(text).split(/\n+/).forEach(function (line) {
      var trimmed = line.trim();
      if (trimmed.length < 4) return;
      var amounts = trimmed.match(/[+-]?\(?\d{1,3}(?:[.,\s]\d{3})*(?:[.,]\d{2})\)?-?|[+-]?\d+[.,]\d{2}-?/g);
      if (!amounts || !amounts.length) return;
      var amountText = amounts[amounts.length - 1];
      /* If two amounts end the line, the first is the purchase and the last
         is often a running balance. */
      if (amounts.length >= 2) amountText = amounts[amounts.length - 2];
      var amount = parseAmount(amountText);
      if (amount === null || amount === 0) return;
      var description = trimmed
        .replace(amountText, " ")
        .replace(/\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b/g, " ")
        .replace(/\b\d{1,2}[-/.]\d{1,2}([-/ .]\d{2,4})?\b/g, " ")
        .replace(/\s+/g, " ").trim();
      if (description.length < 3 || !/[a-zA-Z]/.test(description)) return;
      raw.push({ description: description, amount: amount, purchase: null });
    });
    var creditSigns = raw.filter(function (t) { return isCreditLike(t.description); });
    var purchaseSign;
    if (creditSigns.length) {
      var creditPositive = creditSigns.filter(function (t) { return t.amount > 0; }).length;
      purchaseSign = creditPositive * 2 >= creditSigns.length ? -1 : 1;
    } else {
      var positive = raw.filter(function (t) { return t.amount > 0; }).length;
      purchaseSign = positive * 2 >= raw.length ? 1 : -1;
    }
    return raw.filter(function (t) {
      return (t.amount > 0 ? 1 : -1) === purchaseSign && !isNonPurchase(t.description);
    }).map(function (t) {
      return { description: t.description, amount: Math.abs(t.amount), purchase: true };
    });
  }

  function countInterests(transactions) {
    var counts = {};
    transactions.forEach(function (transaction) {
      interestsFor(transaction.description).forEach(function (id) {
        counts[id] = (counts[id] || 0) + 1;
      });
    });
    return counts;
  }

  function parseStatementText(text, filename) {
    var name = String(filename || "").toLowerCase();
    var transactions;
    if (/<OFX>|<STMTTRN>/i.test(text) || /\.(ofx|qfx)$/.test(name)) {
      transactions = parseOfx(text);
    } else {
      transactions = rowsToTransactions(parseDelimited(text));
      if (!transactions.length) transactions = parsePdfText(text);
    }
    return { transactions: transactions, counts: countInterests(transactions) };
  }

  var SAMPLE_STATEMENT = [
    "Date,Description,Amount",
    "2026-11-02,ICHIRAN RAMEN,-18.40",
    "2026-11-05,BLUE BOTTLE COFFEE,-6.25",
    "2026-11-07,MOVEMENT CLIMBING GYM,-24.00",
    "2026-11-09,WATERSTONES BOOKS,-21.99",
    "2026-11-12,TICKETMASTER CONCERT,-64.00",
    "2026-11-14,THE BOARD GAME TABLE,-15.50",
    "2026-11-16,REI OUTDOOR GEAR,-82.10",
    "2026-11-18,STEAM GAMES,-29.99",
    "2026-11-20,STARBUCKS COFFEE,-5.75",
    "2026-11-22,ICHIRAN RAMEN,-17.90",
    "2026-11-25,AIRBNB,-210.00",
    "2026-11-27,CITY PHARMACY,-12.30",
    "2026-11-28,CARD PAYMENT THANK YOU,450.00",
    "2026-11-29,INTEREST CHARGE,-9.12",
    "2026-11-30,REFUND WATERSTONES BOOKS,21.99"
  ].join("\n");

  var api = {
    INTERESTS: INTERESTS,
    parseAmount: parseAmount,
    parseDelimited: parseDelimited,
    parseStatementText: parseStatementText,
    parsePdfText: parsePdfText,
    parseOfx: parseOfx,
    interestsFor: interestsFor,
    countInterests: countInterests,
    SAMPLE_STATEMENT: SAMPLE_STATEMENT
  };

  root.StatementParser = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
