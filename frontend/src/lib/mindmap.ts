export type MapNode = { label: string; cites: number[]; children: MapNode[] };

// Citation markers in the styles models use: [1], 【1†L1-L3】, 〔1〕, ［1］.
const MARK = /\s*[[【〔［]\s*(\d{1,2})(?:†[^\]】〕］\n]*)?\s*[\]】〕］]/g;
const BULLET = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;

/** Parse a nested markdown bullet list (as the model writes a mind map) into a tree.
 *  Depth comes from indentation (any consistent width, tabs count as 4 spaces); a deeper line becomes a child
 *  of the closest shallower line. Lines that are not bullets are ignored. */
export function parseMindMap(content: string): MapNode[] {
  const roots: MapNode[] = [];
  const stack: { indent: number; node: MapNode }[] = [];
  for (const line of content.replace(/\r\n/g, "\n").split("\n")) {
    const m = BULLET.exec(line.replace(/\t/g, "    "));
    if (!m) continue;
    const cites: number[] = [];
    const label = m[3].replace(MARK, (_, n) => { cites.push(Number(n)); return ""; }).replace(/[*_`]/g, "").trim();
    if (!label) continue;
    const node: MapNode = { label, cites: [...new Set(cites)], children: [] };
    const indent = m[1].length;
    while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop();
    (stack.length ? stack[stack.length - 1].node.children : roots).push(node);
    stack.push({ indent, node });
  }
  return roots;
}

export function countNodes(nodes: MapNode[]): number {
  return nodes.reduce((n, x) => n + 1 + countNodes(x.children), 0);
}
