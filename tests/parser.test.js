"use strict";
const test = require("node:test");
const assert = require("node:assert");
const parser = require("../static/parser.js");

test("sample statement: interests found, sensitive/payment/refund ignored", () => {
  const result = parser.parseStatementText(parser.SAMPLE_STATEMENT, "sample.csv");
  assert.strictEqual(result.counts.ramen, 2);
  assert.strictEqual(result.counts.coffee, 2);
  assert.strictEqual(result.counts.climbing, 1);
  assert.strictEqual(result.counts.books, 1); // refund does not add a count
  assert.ok(result.counts["live-music"]);
  assert.ok(result.counts["board-games"]);
  assert.ok(result.counts.travel);
});

test("varying column names, purchases positive", () => {
  const csv = [
    "Posted,Merchant,Value",
    "2026-01-03,ICHIRAN RAMEN,18.40",
    "2026-01-04,BLUE BOTTLE COFFEE,6.25",
    "2026-01-05,CARD PAYMENT,-450.00",
    "2026-01-06,REFUND BOOKSTORE,-10.00",
  ].join("\n");
  const result = parser.parseStatementText(csv, "x.csv");
  assert.strictEqual(result.counts.ramen, 1);
  assert.strictEqual(result.counts.coffee, 1);
  assert.strictEqual(result.counts.books, undefined);
});

test("no header row", () => {
  const csv = [
    "2026-01-03,ICHIRAN RAMEN,-18.40",
    "2026-01-04,WATERSTONES BOOKS,-12.00",
    "2026-01-05,PAYMENT THANK YOU,300.00",
  ].join("\n");
  const result = parser.parseStatementText(csv, "x.csv");
  assert.strictEqual(result.counts.ramen, 1);
  assert.strictEqual(result.counts.books, 1);
});

test("separate debit and credit columns", () => {
  const csv = [
    "Date,Details,Debit,Credit,Balance",
    "2026-01-03,MOVEMENT CLIMBING GYM,24.00,,976.00",
    "2026-01-04,SALARY,,2000.00,2976.00",
    "2026-01-05,STEAM,29.99,,2946.01",
  ].join("\n");
  const result = parser.parseStatementText(csv, "x.csv");
  assert.strictEqual(result.counts.climbing, 1);
  assert.strictEqual(result.counts["video-games"], 1);
});

test("European numbers and semicolon delimiter", () => {
  const csv = [
    "Datum;Buchungstext;Betrag",
    "03.01.2026;ICHIRAN RAMEN;-18,40",
    "04.01.2026;HOTEL BERLIN;-1.234,56",
    "05.01.2026;GEHALT CARD PAYMENT;2.000,00",
  ].join("\n");
  const result = parser.parseStatementText(csv, "x.csv");
  assert.strictEqual(result.counts.ramen, 1);
  assert.strictEqual(result.counts.travel, 1);
  assert.strictEqual(parser.parseAmount("1.234,56"), 1234.56);
  assert.strictEqual(parser.parseAmount("12,50"), 12.5);
  assert.strictEqual(parser.parseAmount("1,234.56"), 1234.56);
  assert.strictEqual(parser.parseAmount("(12.00)"), -12);
  assert.strictEqual(parser.parseAmount("12.00-"), -12);
});

test("OFX/QFX blocks", () => {
  const ofx = `<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>
    <STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260103<TRNAMT>-18.40<NAME>ICHIRAN RAMEN</STMTTRN>
    <STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20260104<TRNAMT>2000.00<NAME>SALARY</STMTTRN>
    <STMTTRN><TRNTYPE>POS<DTPOSTED>20260105<TRNAMT>-29.99<NAME>STEAM</STMTTRN>
    <STMTTRN><TRNTYPE>FEE<DTPOSTED>20260106<TRNAMT>-5.00<NAME>ANNUAL FEE</STMTTRN>
    </BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>`;
  const result = parser.parseStatementText(ofx, "statement.qfx");
  assert.strictEqual(result.counts.ramen, 1);
  assert.strictEqual(result.counts["video-games"], 1);
});

test("PDF-style text lines", () => {
  const text = [
    "01/03 ICHIRAN RAMEN 18.40",
    "01/04 WATERSTONES BOOKS 12.00",
    "01/05 MOVEMENT CLIMBING GYM 24.00",
    "01/06 CARD PAYMENT THANK YOU -450.00",
  ].join("\n");
  const transactions = parser.parsePdfText(text);
  const counts = parser.countInterests(transactions);
  assert.strictEqual(counts.ramen, 1);
  assert.strictEqual(counts.books, 1);
  assert.strictEqual(counts.climbing, 1);
});

test("sensitive purchases never produce interests", () => {
  const csv = [
    "Date,Description,Amount",
    "2026-01-03,CITY PHARMACY COFFEE,-9.00",
    "2026-01-04,CASINO BOARD GAME NIGHT,-50.00",
    "2026-01-05,WINE SHOP BOOKS,-30.00",
    "2026-01-06,BLUE BOTTLE COFFEE,-6.00",
  ].join("\n");
  const result = parser.parseStatementText(csv, "x.csv");
  assert.strictEqual(result.counts.coffee, 1);
  assert.strictEqual(result.counts["board-games"], undefined);
  assert.strictEqual(result.counts.books, undefined);
});

test("fees, interest and refunds are ignored", () => {
  const csv = [
    "Date,Description,Amount",
    "2026-01-03,ANNUAL FEE COFFEE CLUB,-95.00",
    "2026-01-04,INTEREST CHARGE,-9.12",
    "2026-01-05,REFUND STEAM,29.99",
    "2026-01-06,STEAM,-19.99",
  ].join("\n");
  const result = parser.parseStatementText(csv, "x.csv");
  assert.strictEqual(result.counts.coffee, undefined);
  assert.strictEqual(result.counts["video-games"], 1);
});
