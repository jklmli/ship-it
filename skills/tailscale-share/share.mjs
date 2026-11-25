#!/usr/bin/env node
// Shares a local dev server on the tailnet with `tailscale serve`, one link per git worktree.
//
//   share.mjs up     --worktree <path> --port <dev server port> [--serve-port <n>]
//   share.mjs down   --worktree <path>
//   share.mjs status
//   share.mjs prune                      turn off links whose local target is not listening
//
// What it handles, so nobody has to rediscover it:
// - Vite answers a non-localhost Host with 403, so the link goes through a small
//   proxy that rewrites Host and passes websocket upgrades (hot reload) through.
// - Vite may listen on IPv6 only, so the proxy connects to `localhost`, never 127.0.0.1.
// - Every link needs its own tailnet port; `up` picks the first free one from 8081.
// - The proxy must outlive the agent session, so it is started detached with a log file.
// - A link belongs to a worktree: the proxy checks every 5 minutes that the worktree
//   still exists and, once it is gone, turns its own serve off and exits.
// - The tailnet hostname often does not resolve from an agent's shell, so `up` verifies
//   through the proxy with a tailnet Host header and through the machine's tailnet IP.
import { execFile, spawn } from 'node:child_process'
import { existsSync, mkdirSync, openSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import http from 'node:http'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

const run = promisify(execFile)
const STATE_DIR = path.join(os.homedir(), '.cache', 'tailscale-share')
const FIRST_SERVE_PORT = 8081
const FIRST_PROXY_PORT = 15400
/** A stat every five minutes costs nothing, and a dead link for up to five minutes is harmless. */
const WORKTREE_CHECK_MS = Number(process.env.WORKTREE_CHECK_MS) || 5 * 60 * 1000

const [command, ...rest] = process.argv.slice(2)
const flag = (name) => { const i = rest.indexOf(`--${name}`); return i >= 0 ? rest[i + 1] : undefined }
const fail = (message) => { console.error(message); process.exit(1) }

const stateFile = (worktree) => path.join(STATE_DIR, `${path.resolve(worktree).replace(/[^A-Za-z0-9]+/g, '_')}.json`)
const readState = (file) => { try { return JSON.parse(readFileSync(file, 'utf8')) } catch { return null } }
const alive = (pid) => { try { process.kill(pid, 0); return true } catch { return false } }
// A linked worktree has a `.git` file and the primary clone a `.git` directory; either way it exists.
const worktreeExists = (worktree) => existsSync(path.join(worktree, '.git'))

function listening(port) {
  return new Promise((resolve) => {
    const socket = net.connect(port, 'localhost')
    socket.once('connect', () => { socket.destroy(); resolve(true) })
    socket.once('error', () => resolve(false))
    socket.setTimeout(1500, () => { socket.destroy(); resolve(false) })
  })
}

/** The tailnet ports in use and the local port each one forwards to. */
async function serveTable() {
  const { stdout } = await run('tailscale', ['serve', 'status']).catch(() => ({ stdout: '' }))
  const table = new Map()
  let port = null
  for (const line of stdout.split('\n')) {
    const header = line.match(/^https?:\/\/[^\s:]+(?::(\d+))?\s/)
    if (header) port = Number(header[1] ?? 80)
    const target = line.match(/proxy\s+http:\/\/(?:127\.0\.0\.1|localhost):(\d+)/)
    if (target && port !== null) table.set(port, Number(target[1]))
  }
  return table
}

async function tailnetName() {
  const { stdout } = await run('tailscale', ['status', '--json'])
  return JSON.parse(stdout).Self.DNSName.replace(/\.$/, '')
}

function request(options) {
  return new Promise((resolve) => {
    const req = http.request({ timeout: 20000, ...options }, (res) => { res.resume(); resolve(res.statusCode ?? 0) })
    req.on('error', () => resolve(0))
    req.on('timeout', () => { req.destroy(); resolve(0) })
    req.end()
  })
}

async function up() {
  const worktree = path.resolve(flag('worktree') ?? fail('--worktree <path> is required'))
  const devPort = Number(flag('port')) || fail('--port <dev server port> is required')
  if (!worktreeExists(worktree)) fail(`${worktree} is not a git worktree`)
  if (!(await listening(devPort))) fail(`Nothing is listening on localhost:${devPort}. Start the dev server first.`)

  await down(worktree, true)
  const table = await serveTable()
  let servePort = Number(flag('serve-port')) || FIRST_SERVE_PORT
  if (!flag('serve-port')) while (table.has(servePort)) servePort += 1
  else if (table.has(servePort)) fail(`Tailnet port ${servePort} is already serving localhost:${table.get(servePort)}.`)
  let proxyPort = FIRST_PROXY_PORT
  while (await listening(proxyPort)) proxyPort += 1

  mkdirSync(STATE_DIR, { recursive: true })
  const file = stateFile(worktree)
  const log = openSync(file.replace(/\.json$/, '.log'), 'a')
  const child = spawn(process.execPath, [fileURLToPath(import.meta.url), 'proxy', String(proxyPort), String(devPort), String(servePort), worktree],
    { detached: true, stdio: ['ignore', log, log] })
  child.unref()
  writeFileSync(file, JSON.stringify({ worktree, devPort, proxyPort, servePort, pid: child.pid }))
  for (let i = 0; i < 40 && !(await listening(proxyPort)); i += 1) await new Promise((r) => setTimeout(r, 100))

  await run('tailscale', ['serve', '--bg', `--http=${servePort}`, `http://127.0.0.1:${proxyPort}`])
  const name = await tailnetName()
  const hostHeader = servePort === 80 ? name : `${name}:${servePort}`
  const viaProxy = await request({ host: '127.0.0.1', port: proxyPort, path: '/', headers: { host: hostHeader } })
  const ip = (await run('tailscale', ['ip', '-4'])).stdout.trim().split('\n')[0]
  const viaTailnet = await request({ host: ip, port: servePort, path: '/', headers: { host: hostHeader } })
  console.log(`http://${hostHeader}`)
  console.log(`checked: through the proxy ${viaProxy || 'no answer'}, through the tailnet address ${viaTailnet || 'no answer'}`)
  if (viaProxy !== 200 || viaTailnet !== 200) process.exitCode = 1
}

async function down(worktree, quiet = false) {
  const file = stateFile(worktree)
  const state = readState(file)
  if (!state) { if (!quiet) console.log(`No link recorded for ${worktree}.`); return }
  await run('tailscale', ['serve', `--http=${state.servePort}`, 'off']).catch(() => {})
  if (alive(state.pid)) process.kill(state.pid)
  rmSync(file, { force: true })
  if (!quiet) console.log(`Turned off http port ${state.servePort} for ${worktree}.`)
}

async function status() {
  const table = await serveTable()
  const states = existsSync(STATE_DIR) ? readdirSync(STATE_DIR).filter((f) => f.endsWith('.json')).map((f) => readState(path.join(STATE_DIR, f))).filter(Boolean) : []
  for (const [servePort, target] of [...table].sort((a, b) => a[0] - b[0])) {
    const state = states.find((s) => s.servePort === servePort)
    const up = await listening(target)
    console.log(`tailnet port ${servePort} -> localhost:${target} ${up ? 'listening' : 'NOT LISTENING'}${state ? `  worktree ${state.worktree}${worktreeExists(state.worktree) ? '' : ' (GONE)'}` : '  (not started by this script)'}`)
  }
  if (table.size === 0) console.log('No tailscale serve links.')
}

async function prune() {
  for (const [servePort, target] of await serveTable()) {
    if (await listening(target)) continue
    await run('tailscale', ['serve', `--http=${servePort}`, 'off']).catch(() => {})
    console.log(`Turned off tailnet port ${servePort}: nothing listens on localhost:${target}.`)
  }
}

/** The long-running part: Host-rewriting proxy plus the worktree check. */
function proxy([listenPort, devPort, servePort, worktree]) {
  const host = `localhost:${devPort}`
  const server = http.createServer((req, res) => {
    const upstream = http.request({ host: 'localhost', port: devPort, method: req.method, path: req.url, headers: { ...req.headers, host } },
      (reply) => { res.writeHead(reply.statusCode ?? 502, reply.headers); reply.pipe(res) })
    upstream.on('error', (error) => { res.writeHead(502); res.end(String(error)) })
    req.pipe(upstream)
  })
  server.on('upgrade', (req, socket, head) => {
    const upstream = net.connect(Number(devPort), 'localhost', () => {
      const headers = Object.entries({ ...req.headers, host }).map(([key, value]) => `${key}: ${value}`).join('\r\n')
      upstream.write(`${req.method} ${req.url} HTTP/1.1\r\n${headers}\r\n\r\n`)
      upstream.write(head)
      socket.pipe(upstream).pipe(socket)
    })
    upstream.on('error', () => socket.destroy())
    socket.on('error', () => upstream.destroy())
  })
  setInterval(() => {
    if (worktreeExists(worktree)) return
    console.log(`${new Date().toISOString()} worktree ${worktree} is gone; turning off tailnet port ${servePort}`)
    execFile('tailscale', ['serve', `--http=${servePort}`, 'off'], () => {
      rmSync(stateFile(worktree), { force: true })
      process.exit(0)
    })
  }, WORKTREE_CHECK_MS)
  server.listen(Number(listenPort), '127.0.0.1', () => console.log(`${new Date().toISOString()} proxy ${listenPort} -> ${host} for ${worktree}; tailnet port ${servePort}`))
}

if (command === 'up') await up()
else if (command === 'down') await down(path.resolve(flag('worktree') ?? fail('--worktree <path> is required')))
else if (command === 'status') await status()
else if (command === 'prune') await prune()
else if (command === 'proxy') proxy(rest)
else fail('usage: share.mjs up|down|status|prune (see the comment at the top of this file)')
