function envInteger(env, key, fallback) {
  return Number(env[key] ?? fallback);
}

function pick(env) {
  return envInteger(env, "PI_CTL_COMPACT_AT", 150000);
}
