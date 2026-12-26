// The app does not typeset LaTeX, and models write it anyway, so turn the common forms into plain symbols.

const SYMBOLS: Record<string, string> = {
  times: "×", cdot: "·", div: "÷", pm: "±", approx: "≈", neq: "≠", leq: "≤", le: "≤", geq: "≥", ge: "≥", infty: "∞",
  rightarrow: "→", to: "→", leftarrow: "←", Rightarrow: "⇒", circ: "°", degree: "°", sum: "Σ", int: "∫", partial: "∂",
  alpha: "α", beta: "β", gamma: "γ", delta: "δ", Delta: "Δ", theta: "θ", lambda: "λ", mu: "μ", pi: "π", rho: "ρ",
  sigma: "σ", tau: "τ", phi: "φ", omega: "ω", Omega: "Ω",
  sin: "sin", cos: "cos", tan: "tan", log: "log", ln: "ln",
};
const RAISED: Record<string, string> = { "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹", "-": "⁻", "+": "⁺", n: "ⁿ" };
const LOWERED: Record<string, string> = { "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉" };

const GROUP = "\\{((?:[^{}]|\\{[^{}]*\\})*)\\}"; // {...} with at most one level inside
const wrap = (s: string) => (/^[\p{L}\p{N}.]+$/u.test(s) ? s : `(${s})`);
const script = (body: string, table: Record<string, string>, mark: string) =>
  [...body].every((c) => c in table) ? [...body].map((c) => table[c]).join("") : mark + wrap(body);

function convert(tex: string): string {
  let s = tex;
  for (let previous = ""; previous !== s; ) {
    previous = s;
    s = s
      .replace(new RegExp(`\\\\(?:text|mathrm|mathbf|operatorname)\\s*${GROUP}`, "g"), "$1")
      .replace(new RegExp(`\\\\[dt]?frac\\s*${GROUP}\\s*${GROUP}`, "g"), (_, a, b) => `${wrap(convert(a))}/${wrap(convert(b))}`)
      .replace(new RegExp(`\\\\sqrt\\s*${GROUP}`, "g"), (_, a) => `√${wrap(convert(a))}`);
  }
  return s
    .replace(/\^\s*\{?\\circ\}?/g, "°")
    .replace(/\\(?:left|right)(?![a-zA-Z])/g, "")
    .replace(/\\([a-zA-Z]+)/g, (m, name) => SYMBOLS[name] ?? m)
    .replace(/\^\{([^{}]*)\}|\^([0-9n])/g, (_, group, one) => script(group ?? one, RAISED, "^"))
    .replace(/_\{([^{}]*)\}|_([0-9])/g, (_, group, one) => script(group ?? one, LOWERED, "_"))
    .replace(/\\[,;:!]|~/g, " ")
    .replace(/\\([%$_{}])/g, "$1");
}

// Dollar signs count as maths only around something that looks like maths, so an amount of money is left alone.
const looksLikeMath = (s: string) => /[\\^_=]/.test(s) || /^[a-zA-Zθ]$/.test(s);

/** Plain text for the maths in `text`. Pass only prose: code must be left as it is. */
export function plainMath(text: string): string {
  return text
    // Brackets and parentheses are also ordinary Markdown escapes (a citation written \\[1\\]), so they need maths inside.
    .replace(/\$\$([\s\S]+?)\$\$/g, (_, body) => convert(body.trim()))
    .replace(/\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)/g, (m, a, b) => (looksLikeMath((a ?? b).trim()) ? convert((a ?? b).trim()) : m))
    .replace(/\$(?!\s)([^$\n]+?)(?<!\s)\$/g, (m, body) => (looksLikeMath(body) ? convert(body) : m));
}
