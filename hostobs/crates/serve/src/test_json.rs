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

    /// This number as an `i64`, or `None` when it is not an integer.
    #[must_use]
    pub fn as_i64(&self) -> Option<i64> {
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

    /// This value's boolean.
    #[must_use]
    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Value::Bool(flag) => Some(*flag),
            _ => None,
        }
    }

    /// Whether this value is `null`.
    #[must_use]
    pub fn is_null(&self) -> bool {
        matches!(self, Value::Null)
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
                            return Err(format!("unknown escape `{other}`"));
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
