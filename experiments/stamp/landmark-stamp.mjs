// Prototype: mark every element with the source line that wrote it. Test builds only.
import { parse } from '@babel/parser'
import path from 'path'
export function stamp(root = process.cwd()) {
  return { name: 'landmark-stamp', enforce: 'pre', transform(code, id) {
    const file = id.split('?')[0]
    if (!/\.[jt]sx$/.test(file) || file.includes('node_modules')) return
    const ast = parse(code, { sourceType: 'module', plugins: ['typescript', 'jsx'] })
    const put = []
    const walk = (n) => {
      if (!n || typeof n !== 'object') return
      if (Array.isArray(n)) return n.forEach(walk)
      if (n.type === 'JSXOpeningElement') {
        const name = code.slice(n.name.start, n.name.end), at = `${path.relative(root, file)}:${n.loc.start.line}:${n.loc.start.column + 1}`
        const host = /^[a-z]/.test(name) && !name.includes('.')
        const end = n.typeArguments?.end ?? n.typeParameters?.end ?? n.name.end
        // lm-src: the line with the real tag. lm-use: the outermost component that passed it down.
        if (host) put.push([end, ` data-lm-use="${at}" data-lm-src="${at}"`])
        else if (!/Fragment$|Provider$|^Suspense$/.test(name)) put.push([end, ` data-lm-use="${at}"`])
      }
      for (const k in n) if (k !== 'loc' && k !== 'comments' && k !== 'tokens') walk(n[k])
    }
    walk(ast.program)
    let out = code
    for (const [at, text] of put.sort((a, b) => b[0] - a[0])) out = out.slice(0, at) + text + out.slice(at)
    return { code: out, map: null }
  } }
}
