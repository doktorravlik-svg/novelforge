import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const pluginDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(pluginDir, '..');
const workerPath = path.join(pluginDir, 'worker.py');
const pythonCommand = process.env.NOVELFORGE_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const dataRoot = globalThis.DATA_ROOT || process.cwd();
const databasePath = process.env.NOVELFORGE_DB_PATH || path.join(dataRoot, 'novelforge', 'novelforge.sqlite3');
const registryPath = process.env.NOVELFORGE_REGISTRY_PATH || path.join(repoRoot, 'novelforge_fields.registry.json');
const allowedOperations = new Set([
    'health', 'ensure_branch', 'get_state_version', 'validate_output_contract', 'orchestrate_strict',
    'list_writing_targets', 'list_drafts', 'review_draft', 'reject_draft', 'accept_draft',
    'create_freeform_document', 'create_candidate_from_raw', 'list_freeform_drafts',
    'create_freeform_draft', 'review_freeform_draft', 'reject_freeform_draft',
    'accept_freeform_draft', 'on_swipe', 'on_swipe_delete', 'on_edit', 'on_delete',
]);

export const info = {
    id: 'novelforge',
    name: 'NovelForge Adapter Bridge',
    description: 'Local-only bridge from SillyTavern to the NovelForge SQLite Adapter.',
};

let worker = null;
let lineReader = null;
let nextRequestId = 1;
const pending = new Map();
let workerReady = null;

function failPending(error) {
    for (const [, entry] of pending) entry.reject(error);
    pending.clear();
}

function startWorker() {
    if (worker && worker.exitCode === null) return workerReady;
    fs.mkdirSync(path.dirname(databasePath), { recursive: true });
    worker = spawn(pythonCommand, [workerPath], {
        cwd: repoRoot,
        stdio: ['pipe', 'pipe', 'pipe'],
        env: { ...process.env, NOVELFORGE_DB_PATH: databasePath, NOVELFORGE_REGISTRY_PATH: registryPath },
        windowsHide: true,
    });
    lineReader = createInterface({ input: worker.stdout });
    lineReader.on('line', (line) => {
        let message;
        try { message = JSON.parse(line); }
        catch (error) { console.error('[NovelForge] Invalid worker response:', error); return; }
        const entry = pending.get(message.id);
        if (!entry) return;
        pending.delete(message.id);
        if (message.ok) entry.resolve(message.result);
        else {
            const error = new Error(message.error?.message || 'NovelForge worker error');
            error.name = message.error?.type || 'NovelForgeWorkerError';
            entry.reject(error);
        }
    });
    worker.stderr.on('data', (chunk) => console.error(`[NovelForge worker] ${chunk.toString().trimEnd()}`));
    worker.on('error', (error) => failPending(error));
    worker.on('exit', (code, signal) => {
        const error = new Error(`NovelForge worker exited (code=${code}, signal=${signal})`);
        failPending(error);
        worker = null;
        lineReader?.close();
        lineReader = null;
    });
    workerReady = new Promise((resolve, reject) => {
        const id = nextRequestId++;
        pending.set(id, { resolve, reject });
        worker.stdin.write(JSON.stringify({ id, op: 'health', args: {} }) + '\n');
    });
    return workerReady;
}

async function callWorker(op, args = {}) {
    await startWorker();
    if (!worker || worker.exitCode !== null) throw new Error('NovelForge worker is not running');
    const id = nextRequestId++;
    return new Promise((resolve, reject) => {
        pending.set(id, { resolve, reject });
        const payload = JSON.stringify({ id, op, args });
        if (!worker.stdin.write(payload + '\n')) {
            pending.delete(id);
            reject(new Error('NovelForge worker input buffer is full'));
        }
    });
}

export async function init(router) {
    await startWorker();
    router.get('/health', async (_request, response) => {
        try {
            const health = await callWorker('health');
            response.json({ ok: true, service: 'novelforge', ...health });
        } catch (error) {
            response.status(503).json({ ok: false, error: error.message });
        }
    });
    router.post('/rpc', async (request, response) => {
        const { op, args } = request.body || {};
        if (typeof op !== 'string' || !allowedOperations.has(op)) {
            response.status(400).json({ ok: false, error: 'Unsupported NovelForge operation' });
            return;
        }
        if (args !== undefined && (!args || typeof args !== 'object' || Array.isArray(args))) {
            response.status(400).json({ ok: false, error: 'args must be a JSON object' });
            return;
        }
        if (JSON.stringify(args || {}).length > 2_000_000) {
            response.status(413).json({ ok: false, error: 'NovelForge request is too large' });
            return;
        }
        try {
            const result = await callWorker(op, args || {});
            response.json({ ok: true, result });
        } catch (error) {
            const status = error.name === 'VersionConflict' ? 409 :
                error.name === 'StorageError' || error.name === 'ValidationError' ? 422 : 500;
            response.status(status).json({ ok: false, error: { type: error.name, message: error.message } });
        }
    });
    console.log(`[NovelForge] Local Adapter bridge ready; DB: ${databasePath}`);
}

export async function exit() {
    if (!worker) return;
    const current = worker;
    worker = null;
    lineReader?.close();
    lineReader = null;
    try { current.stdin.end(); } catch { /* worker may already have exited */ }
    await new Promise((resolve) => {
        if (current.exitCode !== null) return resolve();
        const forceKill = setTimeout(() => current.kill(), 3000);
        current.once('exit', () => { clearTimeout(forceKill); resolve(); });
    });
    failPending(new Error('NovelForge plugin is shutting down'));
}