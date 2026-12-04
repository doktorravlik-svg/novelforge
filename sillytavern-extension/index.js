import { getContext, extension_settings, saveSettingsDebounced } from '../../../extensions.js';
import { eventSource, event_types, getRequestHeaders } from '../../../../script.js';

const DEFAULTS = { enabled: false, mode: 'Novel' };
const streamSnapshots = new Map();
const preRegexSnapshots = new Map();
let knownMessageUids = new Set();
let formatterHookInstalled = false;
let branchPromise = null;
let documentPromise = null;
let storageChatId = null;

function uuid(prefix) {
    return `${prefix}-${crypto.randomUUID()}`;
}

function settings() {
    extension_settings.novelforge ??= { ...DEFAULTS };
    extension_settings.novelforge.enabled = Boolean(extension_settings.novelforge.enabled);
    if (!['Novel', 'Co-writer', 'Universal', 'RP'].includes(extension_settings.novelforge.mode)) {
        extension_settings.novelforge.mode = 'Novel';
    }
    return extension_settings.novelforge;
}

async function rpc(op, args = {}) {
    const response = await fetch('/api/plugins/novelforge/rpc', {
        method: 'POST',
        headers: { ...getRequestHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ op, args }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
        const detail = payload.error?.message || payload.error || `HTTP ${response.status}`;
        throw new Error(`NovelForge ${op}: ${detail}`);
    }
    return payload.result;
}

function getChatIdentity(ctx = getContext()) {
    const chatId = String(ctx.chatId || ctx.getCurrentChatId?.() || '');
    if (!chatId || !ctx.chatMetadata) return null;
    ctx.chatMetadata.novelforge ??= {};
    const meta = ctx.chatMetadata.novelforge;
    if (meta.chat_id !== chatId) {
        meta.chat_id = chatId;
        meta.story_uid = uuid('story');
        meta.branch_uid = uuid('branch');
        meta.document_uid = uuid('fdoc');
    }
    return meta;
}

async function ensureChatBranch() {
    const ctx = getContext();
    const identity = getChatIdentity(ctx);
    if (!identity) throw new Error('No active chat metadata is available');
    if (storageChatId !== identity.chat_id) {
        storageChatId = identity.chat_id;
        branchPromise = null;
        documentPromise = null;
    }
    if (!branchPromise) {
        branchPromise = (async () => {
            await rpc('ensure_branch', {
                branch_uid: identity.branch_uid, story_uid: identity.story_uid, chat_uid: identity.chat_id,
            });
            await ctx.saveMetadataDebounced?.();
            return identity;
        })().catch(error => { branchPromise = null; throw error; });
    }
    return branchPromise;
}

async function ensureChatStorage() {
    const identity = await ensureChatBranch();
    if (!documentPromise) {
        documentPromise = (async () => {
            await rpc('create_freeform_document', {
                branch_uid: identity.branch_uid, document_uid: identity.document_uid,
                title: `Freeform — ${identity.chat_id}`,
            });
            return identity;
        })().catch(error => { documentPromise = null; throw error; });
    }
    return documentPromise;
}
function ensureMessageIdentity(message) {
    message.extra ??= {};
    message.extra.novelforge ??= {};
    const messageMeta = message.extra.novelforge;
    message.swipe_info ??= [];
    const savedMessageUid = message.swipe_info
        .map(info => info?.extra?.novelforge?.message_uid)
        .find(Boolean);
    messageMeta.message_uid ||= savedMessageUid || uuid('msg');
    const swipeId = Math.max(0, Number(message.swipe_id || 0));
    message.swipe_info[swipeId] ??= { extra: {} };
    message.swipe_info[swipeId].extra ??= {};
    message.swipe_info[swipeId].extra.novelforge ??= {};
    const swipeMeta = message.swipe_info[swipeId].extra.novelforge;
    swipeMeta.swipe_uid ||= uuid('swipe');
    swipeMeta.revision ||= 1;
    const savedSwipeMap = message.swipe_info
        .map(info => info?.extra?.novelforge?.swipe_uid_map)
        .find(Array.isArray);
    messageMeta.swipe_uid_map ??= savedSwipeMap ? [...savedSwipeMap] : [];
    messageMeta.swipe_uid_map[swipeId] = swipeMeta.swipe_uid;
    messageMeta.active_swipe_uid = swipeMeta.swipe_uid;
    messageMeta.active_swipe_id = swipeId;
    for (const info of message.swipe_info) {
        if (!info) continue;
        info.extra ??= {};
        info.extra.novelforge ??= {};
        info.extra.novelforge.message_uid = messageMeta.message_uid;
        info.extra.novelforge.swipe_uid_map = [...messageMeta.swipe_uid_map];
    }
    return {
        message_uid: messageMeta.message_uid,
        swipe_uid: swipeMeta.swipe_uid,
        swipe_id: swipeId,
        revision: swipeMeta.revision,
        swipe_meta: swipeMeta,
    };
}

async function persistChatIdentity(ctx = getContext()) {
    try { await ctx.saveChat?.(); } catch (error) { console.warn('[NovelForge] Could not save message identity metadata:', error); }
}

function installCaptureHooks() {
    const ctx = getContext();
    if (!formatterHookInstalled && ctx.messageFormatter?.addHook) {
        ctx.messageFormatter.addHook((message, meta) => {
            if (settings().enabled && settings().mode !== 'RP'
                    && meta.messageId >= 0 && !meta.isSystem && !meta.isUser && !meta.isReasoning) {
                preRegexSnapshots.set(Number(meta.messageId), message);
            }
            return message;
        }, { stage: ctx.messageFormatter.stage.BEFORE_REGEX, order: ctx.messageFormatter.order?.EARLIEST ?? 0 });
        formatterHookInstalled = true;
    }
    eventSource.on(event_types.GENERATION_STOPPED, () => {
        const processor = getContext().streamingProcessor;
        const messageId = Number(processor?.messageId);
        if (Number.isInteger(messageId) && messageId >= 0) {
            streamSnapshots.delete(messageId);
            preRegexSnapshots.delete(messageId);
        }
    });
    eventSource.on(event_types.STREAM_TOKEN_RECEIVED, (text) => {
        if (!settings().enabled || settings().mode === 'RP') return;
        const processor = getContext().streamingProcessor;
        const messageId = Number(processor?.messageId);
        if (Number.isInteger(messageId) && messageId >= 0 && typeof text === 'string') {
            // ST 1.19.1 emits the current cumulative stream text, not an append-only token delta.
            streamSnapshots.set(messageId, { text, type: processor?.type || '' });
        }
    });
}

function renderCandidates(drafts) {
    const root = $('#novelforge-candidate-list').empty();
    if (!drafts.length) {
        root.append($('<small>').text('No Candidates in this Freeform document yet.'));
        return;
    }
    for (const draft of drafts) {
        const card = $('<div class="novelforge-candidate-card">');
        card.append($('<div class="novelforge-candidate-meta">').text(
            'Version ' + draft.version_no + ' · ' + draft.status + ' · ' + draft.source_type));
        card.append($('<pre class="novelforge-candidate-content">').text(draft.content));
        if (['candidate', 'review'].includes(draft.status)) {
            const actions = $('<div class="novelforge-candidate-actions">');
            if (draft.status === 'candidate') {
                actions.append($('<button type="button" class="menu_button">')
                    .attr('data-action', 'review').attr('data-draft-uid', draft.draft_uid).text('Review'));
            }
            actions.append($('<button type="button" class="menu_button">')
                .attr('data-action', 'reject').attr('data-draft-uid', draft.draft_uid).text('Reject'));
            actions.append($('<button type="button" class="menu_button">')
                .attr('data-action', 'accept').attr('data-draft-uid', draft.draft_uid).text('Accept'));
            card.append(actions);
        }
        root.append(card);
    }
}

async function refreshCandidates() {
    const identity = await ensureChatStorage();
    const result = await rpc('list_freeform_drafts', {
        branch_uid: identity.branch_uid, document_uid: identity.document_uid,
    });
    renderCandidates(result.drafts || []);
}

async function actOnCandidate(action, draftUid) {
    const identity = await ensureChatStorage();
    const op = { review: 'review_freeform_draft', reject: 'reject_freeform_draft',
        accept: 'accept_freeform_draft' }[action];
    if (!op) return;
    await rpc(op, { branch_uid: identity.branch_uid, document_uid: identity.document_uid,
        draft_uid: draftUid, reason: 'SillyTavern Candidate ' + action, actor: 'user' });
    await refreshCandidates();
}
async function onMessageReceived(messageId, generationType) {
    const cfg = settings();
    if (!cfg.enabled) {
        streamSnapshots.delete(Number(messageId));
        preRegexSnapshots.delete(Number(messageId));
        return;
    }
    const ctx = getContext();
    const processor = ctx.streamingProcessor;
    if (processor && Number(processor.messageId) === Number(messageId)
            && (processor.isStopped || processor.abortController?.signal?.aborted)) {
        streamSnapshots.delete(Number(messageId));
        preRegexSnapshots.delete(Number(messageId));
        return;
    }
    const message = ctx.chat?.[Number(messageId)];
    if (!message || message.is_user || message.is_system) return;
    const identity = await ensureChatBranch();
    const source = ensureMessageIdentity(message);
    if (generationType === 'continue') {
        source.swipe_meta.revision = Math.max(1, Number(source.swipe_meta.revision || 1)) + 1;
        source.revision = source.swipe_meta.revision;
    }
    knownMessageUids.add(source.message_uid);
    const stream = streamSnapshots.get(Number(messageId));
    const preRegex = preRegexSnapshots.get(Number(messageId));
    const useStream = stream && generationType !== 'continue';
    const rawText = useStream ? stream.text : (preRegex || message.mes || '');
    const captureFidelity = useStream ? 'stream_snapshot_pre_cleanup' :
        (preRegex ? 'stored_pre_regex' : 'stored_message_fallback');
    streamSnapshots.delete(Number(messageId));
    preRegexSnapshots.delete(Number(messageId));
    await persistChatIdentity(ctx);
    if (!rawText.trim()) return;
    if (cfg.mode === 'RP') {
        const result = await rpc('orchestrate_strict', {
            branch_uid: identity.branch_uid, message_uid: source.message_uid,
            swipe_uid: source.swipe_uid, source_revision: source.revision,
            raw_text: rawText, mode: 'RP', task: 'rp_turn', persist_state: true,
        });
        console.info('[NovelForge] RP state processing:', result.commit || result.status);
        return;
    }
    const writingIdentity = await ensureChatStorage();
    const result = await rpc('create_candidate_from_raw', {
        branch_uid: writingIdentity.branch_uid, object_type: 'freeform', object_uid: writingIdentity.document_uid,
        raw_text: rawText, mode: cfg.mode, task: 'freeform_generation',
        source_message_uid: source.message_uid, source_swipe_uid: source.swipe_uid,
        source_revision: source.revision, capture_fidelity: captureFidelity,
        reason: `SillyTavern generation (${generationType || 'unknown'})`,
    });
    if (result.status === 'rejected') {
        console.warn('[NovelForge] Generation was not saved as a Candidate:', result.errors);
    } else {
        console.info(`[NovelForge] Candidate ${result.status}:`, result.candidate?.draft_uid || 'existing');
        try { await refreshCandidates(); } catch (error) { console.warn('[NovelForge] Candidate list refresh failed:', error); }
    }
}
async function onMessageUpdated(messageId) {
    const cfg = settings();
    if (!cfg.enabled) return;
    const ctx = getContext();
    const message = ctx.chat?.[Number(messageId)];
    if (!message || message.is_user || message.is_system) return;
    const source = ensureMessageIdentity(message);
    knownMessageUids.add(source.message_uid);
    source.swipe_meta.revision = Math.max(1, Number(source.swipe_meta.revision || 1)) + 1;
    source.revision = source.swipe_meta.revision;
    await persistChatIdentity(ctx);
    try { await rpc('on_edit', { message_uid: source.message_uid, new_revision: source.revision }); }
    catch (error) { console.warn('[NovelForge] Edit lifecycle notification failed:', error); }
}

async function onMessageSwiped(messageId) {
    const cfg = settings();
    if (!cfg.enabled) return;
    const ctx = getContext();
    const message = ctx.chat?.[Number(messageId)];
    if (!message || message.is_user || message.is_system) return;
    const source = ensureMessageIdentity(message);
    knownMessageUids.add(source.message_uid);
    await persistChatIdentity(ctx);
    try { await rpc('on_swipe', { message_uid: source.message_uid, active_swipe_uid: source.swipe_uid }); }
    catch (error) { console.warn('[NovelForge] Swipe lifecycle notification failed:', error); }
}

async function onSwipeDeleted(payload) {
    const cfg = settings();
    if (!cfg.enabled || !payload) return;
    const ctx = getContext();
    const message = ctx.chat?.[Number(payload.messageId)];
    if (!message || message.is_user || message.is_system) return;
    message.extra ??= {};
    message.extra.novelforge ??= {};
    const messageMeta = message.extra.novelforge;
    const savedSwipeMap = (message.swipe_info || [])
        .map(info => info?.extra?.novelforge?.swipe_uid_map)
        .find(Array.isArray);
    const swipeMap = Array.isArray(messageMeta.swipe_uid_map)
        ? messageMeta.swipe_uid_map : (savedSwipeMap ? [...savedSwipeMap] : []);
    const deletedSwipeUid = swipeMap[Number(payload.swipeId)];
    swipeMap.splice(Number(payload.swipeId), 1);
    messageMeta.swipe_uid_map = swipeMap;
    for (const info of (message.swipe_info || [])) {
        info.extra ??= {};
        info.extra.novelforge ??= {};
        info.extra.novelforge.swipe_uid_map = [...swipeMap];
    }
    const source = ensureMessageIdentity(message);
    knownMessageUids.add(source.message_uid);
    await persistChatIdentity(ctx);
    try {
        if (deletedSwipeUid) {
            await rpc('on_swipe_delete', { message_uid: source.message_uid,
                deleted_swipe_uid: deletedSwipeUid, active_swipe_uid: source.swipe_uid });
        } else {
            await rpc('on_swipe', { message_uid: source.message_uid, active_swipe_uid: source.swipe_uid });
        }
    } catch (error) { console.warn('[NovelForge] Swipe-delete reconciliation failed:', error); }
}

async function onMessagesDeleted() {
    const cfg = settings();
    if (!cfg.enabled) return;
    const ctx = getContext();
    const current = new Set((ctx.chat || []).map(message => message?.extra?.novelforge?.message_uid).filter(Boolean));
    const removed = [...knownMessageUids].filter(uid => !current.has(uid));
    knownMessageUids = current;
    for (const messageUid of removed) {
        try { await rpc('on_delete', { message_uid: messageUid }); }
        catch (error) { console.warn('[NovelForge] Delete lifecycle notification failed:', error); }
    }
}

async function onChatChanged() {
    streamSnapshots.clear();
    preRegexSnapshots.clear();
    knownMessageUids = new Set((getContext().chat || []).map(message => message?.extra?.novelforge?.message_uid).filter(Boolean));
    branchPromise = null;
    documentPromise = null;
    storageChatId = null;
    if (settings().enabled) {
        try {
            await ensureChatBranch();
            if (settings().mode !== 'RP') { await ensureChatStorage(); await refreshCandidates(); }
        } catch (error) { console.warn('[NovelForge] Chat initialization failed:', error); }
    }
}

async function renderSettings() {
    const cfg = settings();
    if (!document.getElementById('novelforge-extension-settings')) {
        $('#extensions_settings').append(`
            <div id="novelforge-extension-settings" class="extension_settings">
                <div class="inline-drawer">
                    <div class="inline-drawer-toggle inline-drawer-header">
                        <b>NovelForge</b><div class="inline-drawer-icon fa-solid fa-circle-chevron-down"></div>
                    </div>
                    <div class="inline-drawer-content">
                        <label class="checkbox_label"><input id="novelforge-enabled" type="checkbox"> Capture writing generations as Candidates</label>
                        <label for="novelforge-mode">Writing mode</label>
                        <select id="novelforge-mode" class="text_pole">
                            <option value="Novel">Novel</option><option value="Co-writer">Co-writer</option>
                            <option value="Universal">Universal</option><option value="RP">RP (no manuscript Candidate)</option>
                        </select>
                        <small>Freeform is used until a Scene/Chapter target selector is added. RP validates and persists allowed state updates without creating manuscript Candidates.</small>
                        <div class="novelforge-candidate-toolbar">
                            <b>Freeform Candidates</b>
                            <button id="novelforge-refresh-candidates" type="button" class="menu_button">Refresh</button>
                        </div>
                        <div id="novelforge-candidate-list"></div>
                    </div>
                </div>
            </div>`);
    }
    $('#novelforge-enabled').prop('checked', cfg.enabled).off('change').on('change', async function () {
        cfg.enabled = Boolean(this.checked);
        saveSettingsDebounced();
        if (cfg.enabled) {
            try { await ensureChatBranch(); if (cfg.mode !== 'RP') await ensureChatStorage(); }
            catch (error) { console.warn(error); }
        }
    });
    $('#novelforge-mode').val(cfg.mode).off('change').on('change', function () {
        cfg.mode = this.value;
        saveSettingsDebounced();
        if (cfg.enabled) {
            void (async () => {
                await ensureChatBranch();
                if (cfg.mode !== 'RP') await ensureChatStorage();
            })().catch(error => console.warn('[NovelForge] Mode initialization failed:', error));
        }
    });
    $('#novelforge-refresh-candidates').off('click').on('click', async () => {
        try { await refreshCandidates(); }
        catch (error) { console.warn('[NovelForge] Candidate refresh failed:', error); }
    });
    $('#novelforge-candidate-list').off('click', 'button[data-action]').on('click', 'button[data-action]', async function () {
        const button = $(this).prop('disabled', true);
        try { await actOnCandidate(button.attr('data-action'), button.attr('data-draft-uid')); }
        catch (error) { console.warn('[NovelForge] Candidate action failed:', error); }
        finally { button.prop('disabled', false); }
    });
}

export async function init() {
    settings();
    installCaptureHooks();
    await renderSettings();
    eventSource.on(event_types.CHAT_CHANGED, () => { void onChatChanged().catch(error => console.warn('[NovelForge] Chat-change handler failed:', error)); });
    eventSource.on(event_types.MESSAGE_RECEIVED, (messageId, type) => { void onMessageReceived(messageId, type).catch(error => console.warn('[NovelForge] Message capture failed:', error)); });
    eventSource.on(event_types.MESSAGE_UPDATED, (messageId) => { void onMessageUpdated(messageId).catch(error => console.warn('[NovelForge] Message-update handler failed:', error)); });
    eventSource.on(event_types.MESSAGE_SWIPED, (messageId) => { void onMessageSwiped(messageId).catch(error => console.warn('[NovelForge] Swipe handler failed:', error)); });
    eventSource.on(event_types.MESSAGE_SWIPE_DELETED, (payload) => { void onSwipeDeleted(payload).catch(error => console.warn('[NovelForge] Swipe-delete handler failed:', error)); });
    eventSource.on(event_types.MESSAGE_DELETED, () => { void onMessagesDeleted().catch(error => console.warn('[NovelForge] Message-delete handler failed:', error)); });
    knownMessageUids = new Set((getContext().chat || []).map(message => message?.extra?.novelforge?.message_uid).filter(Boolean));
    if (settings().enabled) {
        try {
            await ensureChatBranch();
            if (settings().mode !== 'RP') { await ensureChatStorage(); await refreshCandidates(); }
        } catch (error) { console.warn('[NovelForge] Startup failed:', error); }
    }
}