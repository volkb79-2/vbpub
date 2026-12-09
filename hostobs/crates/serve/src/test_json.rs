//! A minimal JSON reader for this crate's tests.
//!
//! `hostobs-serve` has no JSON dependency: the lane build is locked and offline, and the
//! crate itself never parses JSON (the wire is frames and the reply bodies are built as
//! text). Two test modules still read JSON — the `procs` reply bodies and the frozen
//! `p5b3-series-plans.json` oracle — so this reader covers exactly what those payloads use:
//! objects, arrays, strings, integers and fractions, booleans, and `null`.

use std::collections::BTreeMap;

/// One parsed JSON value. Numbers keep their written form so a test can read the exact
/// integer it expects without a floating-point detour.
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    /// `null`.
    Null,
    /// `true` or `false`.
    Bool(bool),
    /// A number, as written (an integer or a fraction, in any exponent form).
    Number(String),
    /// A string body, unescaped.
    Str(String),
    /// An array, in order.
    Arr(Vec<Value>),
    /// An object; keys are stored in their encoded order.
    Obj(BTreeMap<String, Value>),
}

static NULL: Value = Value::Null;

impl Value {
    /// This number as a `u64`, or `None` when it is not a non-negative integer.
    #[must_use]
    pub fn as_u64(&self) -> Option<u64> {
        match self {
            Value::Number(text) => text.parse().ok(),
            _ => None,
        }
    }

    /// This string's body.
    #[must_use]
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Value::Str(text) => Some(text),
            _ => None,
        }
    }

    /// This array's items.
    #[must_use]
    pub fn as_array(&self) -> Option<&[Value]> {
        match self {
            Value::Arr(items) => Some(items),
            _ => None,
        }
    }
}

impl From<u64> for Value {
    fn from(number: u64) -> Value {
        Value::Number(number.to_string())
    }
}

impl From<i32> for Value {
    fn from(number: i32) -> Value {
        Value::Number(number.to_string())
    }
}

impl From<i64> for Value {
    fn from(number: i64) -> Value {
        Value::Number(number.to_string())
    }
}

impl From<&str> for Value {
    fn from(text: &str) -> Value {
        Value::Str(text.to_string())
    }
}

impl std::ops::Index<&str> for Value {
    type Output = Value;

    /// A missing member reads as `null`, so an assertion names the absence it expected.
    fn index(&self, key: &str) -> &Value {
        match self {
            Value::Obj(members) => members.get(key).unwrap_or(&NULL),
            _ => &NULL,
        }
    }
}

impl std::ops::Index<usize> for Value {
    type Output = Value;

    /// An index past the array reads as `null`, like a missing member.
    fn index(&self, index: usize) -> &Value {
        match self {
            Value::Arr(items) => items.get(index).unwrap_or(&NULL),
            _ => &NULL,
        }
    }
}

/// Parse one JSON document.
///
/// # Errors
/// Returns the offset and the reason when the bytes are not one complete JSON value.
pub fn parse(bytes: &[u8]) -> Result<Value, String> {
    let mut parser = Parser { bytes, at: 0 };
    let value = parser.value()?;
    parser.skip_space();
    if parser.at == bytes.len() {
        Ok(value)
    } else {
        Err(format!("trailing bytes at offset {}", parser.at))
    }
}

struct Parser<'a> {
    bytes: &'a [u8],
    at: usize,
}

impl Parser<'_> {
    fn skip_space(&mut self) {
        while let Some(&byte) = self.bytes.get(self.at) {
            if matches!(byte, b' ' | b'\t' | b'\n' | b'\r') {
                self.at += 1;
            } else {
                break;
            }
        }
    }

    fn value(&mut self) -> Result<Value, String> {
        self.skip_space();
        match self.bytes.get(self.at) {
            Some(b'{') => self.object(),
            Some(b'[') => self.array(),
            Some(b'"') => Ok(Value::Str(self.string()?)),
            Some(b't') => {
                self.literal(b"true")?;
                Ok(Value::Bool(true))
            }
            Some(b'f') => {
                self.literal(b"false")?;
                Ok(Value::Bool(false))
            }
            Some(b'n') => {
                self.literal(b"null")?;
                Ok(Value::Null)
            }
            Some(_) => self.number(),
            None => Err("unexpected end of input".to_string()),
        }
    }

    fn literal(&mut self, text: &[u8]) -> Result<(), String> {
        if self.bytes.get(self.at..self.at + text.len()) == Some(text) {
            self.at += text.len();
            Ok(())
        } else {
            Err(format!(
                "expected `{}` at offset {}",
                String::from_utf8_lossy(text),
                self.at
            ))
        }
    }

    fn object(&mut self) -> Result<Value, String> {
        self.at += 1;
        let mut members = BTreeMap::new();
        self.skip_space();
        if self.bytes.get(self.at) == Some(&b'}') {
            self.at += 1;
            return Ok(Value::Obj(members));
        }
        loop {
            self.skip_space();
            let key = self.string()?;
            self.skip_space();
            if self.bytes.get(self.at) != Some(&b':') {
                return Err(format!("expected `:` at offset {}", self.at));
            }
            self.at += 1;
            let value = self.value()?;
            members.insert(key, value);
            self.skip_space();
            match self.bytes.get(self.at) {
                Some(b',') => self.at += 1,
                Some(b'}') => {
                    self.at += 1;
                    return Ok(Value::Obj(members));
                }
                _ => return Err(format!("expected `,` or `}}` at offset {}", self.at)),
            }
        }
    }

    fn array(&mut self) -> Result<Value, String> {
        self.at += 1;
        let mut items = Vec::new();
        self.skip_space();
        if self.bytes.get(self.at) == Some(&b']') {
            self.at += 1;
            return Ok(Value::Arr(items));
        }
        loop {
            items.push(self.value()?);
            self.skip_space();
            match self.bytes.get(self.at) {
                Some(b',') => self.at += 1,
                Some(b']') => {
                    self.at += 1;
                    return Ok(Value::Arr(items));
                }
                _ => return Err(format!("expected `,` or `]` at offset {}", self.at)),
            }
        }
    }

    fn string(&mut self) -> Result<String, String> {
        if self.bytes.get(self.at) != Some(&b'"') {
            return Err(format!("expected `\"` at offset {}", self.at));
        }
        self.at += 1;
        let mut body = Vec::new();
        loop {
            let byte = *self
                .bytes
                .get(self.at)
                .ok_or_else(|| "unterminated string".to_string())?;
            self.at += 1;
            match byte {
                b'"' => {
                    return String::from_utf8(body).map_err(|_| "string is not UTF-8".to_string())
                }
                b'\\' => {
                    let escape = *self
                        .bytes
                        .get(self.at)
                        .ok_or_else(|| "unterminated escape".to_string())?;
                    self.at += 1;
                    match escape {
                        b'"' => body.push(b'"'),
                        b'\\' => body.push(b'\\'),
                        b'/' => body.push(b'/'),
                        b'n' => body.push(b'\n'),
                        b't' => body.push(b'\t'),
                        b'r' => body.push(b'\r'),
                        b'b' => body.push(8),
                        b'f' => body.push(12),
                        b'u' => {
                            let digits = self
                                .bytes
                                .get(self.at..self.at + 4)
                                .ok_or_else(|| "truncated \\u escape".to_string())?;
                            self.at += 4;
                            let text = String::from_utf8_lossy(digits).into_owned();
                            let code = u32::from_str_radix(&text, 16)
                                .map_err(|_| format!("bad \\u escape `{text}`"))?;
                            let ch = char::from_u32(code)
                                .ok_or_else(|| format!("surrogate \\u escape `{text}`"))?;
                            body.extend_from_slice(ch.to_string().as_bytes());
                        }
                        other => {
                            return Err(format!("unknown escape `{}`", char::from(other)));
                        }
                    }
                }
                _ => body.push(byte),
            }
        }
    }

    fn number(&mut self) -> Result<Value, String> {
        let start = self.at;
        while let Some(&byte) = self.bytes.get(self.at) {
            let numeric = byte.is_ascii_digit() || matches!(byte, b'-' | b'+' | b'.' | b'e' | b'E');
            if numeric {
                self.at += 1;
            } else {
                break;
            }
        }
        if start == self.at {
            return Err(format!("expected a value at offset {start}"));
        }
        Ok(Value::Number(
            String::from_utf8_lossy(&self.bytes[start..self.at]).into_owned(),
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::{parse, Value};

    /// Every accessor answers `None` for a value of another kind, so a test that reads the
    /// wrong kind names the absence instead of panicking.
    #[test]
    fn accessors_refuse_the_wrong_kind() {
        let text = parse(b"\"a\"").expect("a string");
        assert_eq!(text.as_u64(), None);
        assert_eq!(text.as_array(), None);
        assert_eq!(text.as_str(), Some("a"));

        let number = parse(b"7").expect("a number");
        assert_eq!(number.as_str(), None);
        assert_eq!(number.as_array(), None);
        assert_eq!(number.as_u64(), Some(7));

        let array = parse(b"[1,2]").expect("an array");
        assert_eq!(array.as_u64(), None);
        assert_eq!(array.as_str(), None);
        assert_eq!(array.as_array().expect("an array").len(), 2);

        // A fraction and a negative integer are numbers, but not `u64`s.
        assert_eq!(parse(b"1.5").expect("a fraction").as_u64(), None);
        assert_eq!(parse(b"-3").expect("a negative").as_u64(), None);
    }

    /// `From` builds the same value the parser would, for every kind a test pins.
    #[test]
    fn from_builds_the_parsed_value() {
        assert_eq!(parse(b"9").expect("a number"), Value::from(9_u64));
        assert_eq!(parse(b"9").expect("a number"), Value::from(9_i32));
        assert_eq!(parse(b"-9").expect("a number"), Value::from(-9_i32));
        assert_eq!(parse(b"9").expect("a number"), Value::from(9_i64));
        assert_eq!(parse(b"\"x\"").expect("a string"), Value::from("x"));
    }

    /// Reading a member or an index off another kind reads as `null`, and so does a member
    /// the object does not have: the assertion then names the absence it expected.
    #[test]
    fn indexing_off_kind_or_past_the_end_reads_null() {
        let object = parse(b"{\"a\":1}").expect("an object");
        assert_eq!(object["missing"], Value::Null);
        assert_eq!(object["a"].as_u64(), Some(1));

        let array = parse(b"[1]").expect("an array");
        assert_eq!(array[3], Value::Null);

        let number = parse(b"7").expect("a number");
        assert_eq!(number["a"], Value::Null);
        assert_eq!(number[0], Value::Null);
    }

    /// An empty object and an empty array are legal and carry no members.
    #[test]
    fn empty_object_and_array_parse() {
        assert_eq!(
            parse(b"{}").expect("an object"),
            Value::Obj(Default::default())
        );
        assert_eq!(
            parse(b"{ }").expect("an object"),
            Value::Obj(Default::default())
        );
        assert_eq!(parse(b"[]").expect("an array"), Value::Arr(Vec::new()));
        assert_eq!(parse(b"[ ]").expect("an array"), Value::Arr(Vec::new()));
    }

    /// A document is exactly one value: anything after it is refused with the offset it starts
    /// at, so a caller cannot silently read a prefix.
    #[test]
    fn a_trailing_value_is_refused_at_its_offset() {
        let error = parse(b"1 2").expect_err("two values");
        assert_eq!(error, "trailing bytes at offset 2");
        let error = parse(b"{}x").expect_err("trailing byte");
        assert_eq!(error, "trailing bytes at offset 2");
    }

    /// Truncated input is refused at the point it ran out: the whole document is required.
    #[test]
    fn truncated_input_names_where_it_ran_out() {
        assert_eq!(parse(b"").expect_err("empty"), "unexpected end of input");
        assert_eq!(
            parse(b"  ").expect_err("whitespace only"),
            "unexpected end of input"
        );
        assert_eq!(
            parse(b"\"abc").expect_err("unterminated"),
            "unterminated string"
        );
        assert_eq!(
            parse(b"\"ab\\").expect_err("unterminated escape"),
            "unterminated escape"
        );
        assert_eq!(
            parse(b"[1").expect_err("unterminated array"),
            "expected `,` or `]` at offset 2"
        );
    }

    /// A literal spelling is required in full (`true`, `false`, `null`), so `tru` is not `true`.
    #[test]
    fn a_short_literal_is_refused_where_it_diverges() {
        assert_eq!(
            parse(b"tru").expect_err("short true"),
            "expected `true` at offset 0"
        );
        assert_eq!(
            parse(b"nul").expect_err("short null"),
            "expected `null` at offset 0"
        );
        assert_eq!(
            parse(b"fals").expect_err("short false"),
            "expected `false` at offset 0"
        );
        assert_eq!(parse(b"true").expect("true"), Value::Bool(true));
        assert_eq!(parse(b"false").expect("false"), Value::Bool(false));
        assert_eq!(parse(b"null").expect("null"), Value::Null);
        // `truex` is `true` plus a trailing byte, not the literal `true` and not a number.
        assert_eq!(
            parse(b"truex").expect_err("trailing"),
            "trailing bytes at offset 4"
        );
    }

    /// An object requires a quoted key, a `:`, and then `,` or `}`: each missing punctuation
    /// is refused at the offset where it was expected.
    #[test]
    fn an_object_names_the_punctuation_it_misses() {
        assert_eq!(
            parse(b"{1:2}").expect_err("unquoted key"),
            "expected `\"` at offset 1"
        );
        assert_eq!(
            parse(b"{\"a\" 1}").expect_err("no colon"),
            "expected `:` at offset 5"
        );
        assert_eq!(
            parse(b"{\"a\":1 \"b\":2}").expect_err("no comma"),
            "expected `,` or `}` at offset 7"
        );
        assert_eq!(
            parse(b"{\"a\":}").expect_err("no value"),
            "expected a value at offset 5"
        );
    }

    /// An array requires `,` or `]` after each item, and each item is a value.
    #[test]
    fn an_array_names_the_separator_it_misses() {
        assert_eq!(
            parse(b"[1 2]").expect_err("no comma"),
            "expected `,` or `]` at offset 3"
        );
        assert_eq!(
            parse(b"[,]").expect_err("no value"),
            "expected a value at offset 1"
        );
        assert_eq!(
            parse(b"{,}").expect_err("no key"),
            "expected `\"` at offset 1"
        );
    }

    /// Every escape JSON defines is decoded to its character.
    #[test]
    fn every_escape_is_decoded() {
        let text = br#""\"\\\/\n\t\r\b\f""#;
        assert_eq!(
            parse(text).expect("escapes").as_str(),
            Some("\"\\/\n\t\r\u{8}\u{c}")
        );
        assert_eq!(
            parse(br#""\u00e9\u0041""#).expect("unicode").as_str(),
            Some("éA")
        );
        // A raw non-ASCII byte is kept as written; only the bytes are unescaped.
        assert_eq!(
            parse(b"\"\xc3\xa9\"").expect("utf8 body").as_str(),
            Some("é")
        );
    }

    /// A malformed escape is refused with its own reason: truncated, non-hex, surrogate, and
    /// one JSON does not define.
    #[test]
    fn a_bad_escape_is_refused_with_its_reason() {
        assert_eq!(
            parse(b"\"\\u12\"").expect_err("truncated unicode"),
            "truncated \\u escape"
        );
        assert_eq!(
            parse(b"\"\\uZZZZ\"").expect_err("non-hex unicode"),
            "bad \\u escape `ZZZZ`"
        );
        assert_eq!(
            parse(b"\"\\uD800\"").expect_err("surrogate"),
            "surrogate \\u escape `D800`"
        );
        assert_eq!(
            parse(b"\"\\q\"").expect_err("unknown escape"),
            "unknown escape `q`"
        );
    }

    /// A string body must be UTF-8, and a number run must start with a number byte: neither
    /// is accepted by accident.
    #[test]
    fn a_bad_body_or_stray_byte_is_refused() {
        assert_eq!(
            parse(b"\"\xff\"").expect_err("not utf8"),
            "string is not UTF-8"
        );
        assert_eq!(
            parse(b"?").expect_err("stray byte"),
            "expected a value at offset 0"
        );
        // Numbers keep their written form, so a test can read the exact integer it expects.
        assert_eq!(
            parse(b"1.5e-3").expect("fraction"),
            Value::Number("1.5e-3".to_string())
        );
    }
}
