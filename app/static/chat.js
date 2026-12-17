const form = document.querySelector('#chat-form');
const input = document.querySelector('#message');
const messages = document.querySelector('#messages');
const send = document.querySelector('#send');
const clear = document.querySelector('#clear');
const status = document.querySelector('#status');
const error = document.querySelector('#error');
const suggestions = document.querySelectorAll('[data-question]');
const attach = document.querySelector('#attach');
const photoInput = document.querySelector('#photo');
const attachment = document.querySelector('#attachment');
const attachmentName = document.querySelector('#attachment-name');
const removePhoto = document.querySelector('#remove-photo');
const identity = document.querySelector('#identity');
const customerSelect = document.querySelector('#customer');
const ORDER_STATUS = { pending_payment: 'Waiting for payment', processing: 'Being prepared', shipped: 'Shipped',
  delivered: 'Delivered', cancelled: 'Cancelled' };
const DEFAULT_PHOTO_QUESTION = 'Ini produk atau fitur apa, dan bagaimana cara memakainya?';
let busy = false;
let selectedPhoto = null;
let uploadLimits = null;
let idleStatus = 'Ready for a question';
// Retain validated metadata for application logic; this is page-local, not model memory.
const assistantResponses = [];
const conversationHistory = [];
let conversationSummary = '';
let memoryLimits = null;
let productName = 'our product';

// Images are not kept in memory. A short note lets follow-up questions keep the identified model.
function photoNote(identification) {
  if (!identification) return '[Foto terlampir]';
  if (identification.status === 'identified') return `[Foto terlampir: dikenali sebagai ${identification.product_name}]`;
  if (identification.status === 'ambiguous') return `[Foto terlampir: belum pasti — ${identification.candidate_names.join(' atau ')}]`;
  return '[Foto terlampir: tidak dikenali]';
}

function withPhotoNote(question, identification) {
  const note = photoNote(identification);
  const limit = (memoryLimits && memoryLimits.message_characters) || 4000;
  return Array.from(question).slice(0, limit - Array.from(note).length - 1).join('') + '\n' + note;
}

function identificationText(identification) {
  if (!identification) return '';
  if (identification.status === 'identified') {
    return `Photo check: looks like ${identification.product_name} (AI guess; please check it matches what you see).` +
      (identification.manual_available ? '' : ' No guide is available for it yet.');
  }
  if (identification.status === 'ambiguous') return `Photo check: not sure which one. Possible: ${identification.candidate_names.join(', ')}.`;
  if (identification.status === 'unclear_image') return 'Photo check: the image is too unclear to identify.';
  return 'Photo check: nothing supported was recognized.';
}

function orderText(order) {
  const items = order.items.map((item) => `${item.quantity}× ${item.name}`).join(', ');
  let text = `${order.order_id} · ${ORDER_STATUS[order.status] || order.status} · ${items}`;
  if (order.shipment) {
    if (order.shipment.shipped_at) text += ` · shipped ${order.shipment.shipped_at.slice(0, 10)}`;
    text += ` · ${order.shipment.carrier} ${order.shipment.tracking_number} (${order.shipment.status.replaceAll('_', ' ')}`;
    text += order.shipment.estimated_delivery ? `, est. ${order.shipment.estimated_delivery})` : ')';
  }
  if (order.returns.length) text += ` · Return ${order.returns[order.returns.length - 1].status}`;
  return text;
}

function citationText(citation) {
  const where = Number.isInteger(citation.page) ? `${citation.title}, p. ${citation.page}` : citation.section;
  return `${where} (version ${citation.version.slice(0, 8)})`;
}

function showPhoto(file) {
  selectedPhoto = file;
  attachment.hidden = !file;
  attachmentName.textContent = file ? `Photo: ${file.name}` : '';
  if (!file) photoInput.value = '';
}

function rememberExchange(question, answer) {
  conversationHistory.push({ role: 'user', content: question }, { role: 'assistant', content: answer });
}

function needsSummary() {
  const encoder = new TextEncoder();
  const characters = conversationHistory.reduce((total, item) => total + Array.from(item.content).length, 0);
  const bytes = encoder.encode(conversationSummary).length +
    conversationHistory.reduce((total, item) => total + encoder.encode(item.content).length, 0);
  const estimate = Math.ceil(bytes / memoryLimits.token_estimate_bytes);
  return conversationHistory.length > memoryLimits.history_messages ||
    characters > memoryLimits.history_characters || estimate > memoryLimits.summary_trigger_tokens;
}

async function updateSummary() {
  if (!needsSummary() || conversationHistory.length < 4) return;
  status.textContent = 'Updating conversation context…';
  const response = await fetch('/memory/summarize', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ summary: conversationSummary, history: conversationHistory }),
    signal: AbortSignal.timeout(45000),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not update conversation context. Please retry.');
  if (typeof data.summary !== 'string' || !data.summary.trim() ||
      Array.from(data.summary).length > memoryLimits.summary_characters || !Array.isArray(data.history)) {
    throw new Error('The summary format was invalid. Your history has been kept.');
  }
  const remaining = data.history;
  const removed = conversationHistory.length - remaining.length;
  if (removed < 2 || removed % 2 !== 0 || remaining.length < 2 ||
      remaining.length > memoryLimits.history_messages ||
      remaining.some((item, index) => item.role !== conversationHistory[removed + index].role ||
        item.content !== conversationHistory[removed + index].content) ||
      remaining.reduce((total, item) => total + Array.from(item.content).length, 0) > memoryLimits.history_characters) {
    throw new Error('The summary history was invalid. Your history has been kept.');
  }
  // Commit both pieces together only after the entire response has been checked.
  conversationSummary = data.summary;
  conversationHistory.splice(0, removed);
}

function addMessage(role, text, response = null, photoName = '') {
  const article = document.createElement('article');
  article.className = `message ${role}`;
  const speaker = document.createElement('p');
  speaker.className = 'speaker';
  speaker.textContent = role === 'user' ? 'YOU' : 'ASSISTANT';
  const bubble = document.createElement('p');
  bubble.className = 'bubble';
  // Treat both customer input and model output as text, never executable HTML.
  bubble.textContent = text;
  article.append(speaker, bubble);
  if (photoName) {
    const photo = document.createElement('p');
    photo.className = 'photo-note';
    photo.textContent = `Photo attached: ${photoName}`;
    article.append(photo);
  }
  if (response && response.identification) {
    const check = document.createElement('p');
    check.className = 'photo-note';
    check.textContent = identificationText(response.identification);
    article.append(check);
  }
  // Order lines come straight from the database tool result, not from the model's text.
  if (response && Array.isArray(response.orders)) {
    for (const order of response.orders) {
      const card = document.createElement('p');
      card.className = 'order-note';
      card.textContent = 'Order record: ' + orderText(order);
      article.append(card);
    }
  }
  if (response && Array.isArray(response.citations) && response.citations.length) {
    const sources = document.createElement('p');
    sources.className = 'source-note';
    sources.textContent = 'Sources: ' + response.citations.map(citationText).join('; ');
    article.append(sources);
  }
  if (response) {
    article.dataset.intent = response.intent;
    if (response.requires_human) {
      const note = document.createElement('p');
      note.className = 'support-note';
      note.textContent = 'Human support recommended. No ticket has been created.';
      article.append(note);
    }
  }
  messages.append(article);
  messages.scrollTop = messages.scrollHeight;
  return article;
}

function setBusy(value) {
  busy = value;
  send.disabled = clear.disabled = input.disabled = attach.disabled = removePhoto.disabled = value;
  suggestions.forEach((button) => { button.disabled = value; });
  status.textContent = value ? 'Thinking…' : idleStatus;
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (busy) return;
  const photo = selectedPhoto;
  const typed = input.value.trim();
  const message = typed || (photo ? DEFAULT_PHOTO_QUESTION : '');
  if (!message) {
    input.setCustomValidity('Please type a message.');
    input.reportValidity();
    return;
  }
  error.hidden = true;
  const userMessage = addMessage('user', message, null, photo ? photo.name : '');
  input.value = '';
  setBusy(true);
  try {
    await configurationReady;
    if (!memoryLimits) await checkConfiguration();
    if (!memoryLimits) throw new Error('Cannot load conversation settings. Check the server and retry.');
    await updateSummary();
    status.textContent = photo ? 'Checking the photo…' : 'Thinking…';
    const state = JSON.stringify({ message, history: conversationHistory, summary: conversationSummary });
    let request = { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: state, signal: AbortSignal.timeout(45000) };
    if (photo) {
      const form = new FormData();
      form.append('payload', state);
      form.append('image', photo, photo.name);
      // The browser sets the multipart boundary header; identification + answer need extra time.
      request = { method: 'POST', body: form, signal: AbortSignal.timeout(60000) };
    }
    const response = await fetch(photo ? '/chat/image' : '/chat', request);
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The request failed. Please try again.');
    if (typeof data.answer !== 'string' || !data.answer.trim()) throw new Error('No reply was received. Please try again.');
    if (typeof data.intent !== 'string' || typeof data.requires_human !== 'boolean') throw new Error('The reply format was invalid. Please try again.');
    assistantResponses.push(data);
    addMessage('assistant', data.answer, data);
    rememberExchange(photo ? withPhotoNote(message, data.identification) : message, data.answer);
    showPhoto(null);
  } catch (failure) {
    // Keep both the draft and the selected photo so retry needs no re-selection.
    userMessage.remove();
    input.value = typed;
    error.textContent = failure.name === 'TimeoutError'
      ? 'The request timed out. Your message is ready to retry.'
      : failure instanceof TypeError || failure instanceof SyntaxError
        ? 'Cannot reach the chat server. Check that it is running and try again.'
        : failure.message;
    error.hidden = false;
  } finally {
    setBusy(false);
    input.focus();
  }
});

input.addEventListener('input', () => input.setCustomValidity(''));
input.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

attach.addEventListener('click', () => photoInput.click());
photoInput.addEventListener('change', () => {
  const file = photoInput.files && photoInput.files[0];
  if (!file) return;
  error.hidden = true;
  // Convenience checks only; the server validates the actual bytes.
  if (uploadLimits && !uploadLimits.types.includes(file.type)) {
    showPhoto(null);
    error.textContent = 'Unsupported file type. Choose a PNG, JPEG, or WebP photo.';
    error.hidden = false;
  } else if (uploadLimits && file.size > uploadLimits.max_bytes) {
    showPhoto(null);
    error.textContent = `Photos must be ${Math.floor(uploadLimits.max_bytes / 1048576)} MB or smaller.`;
    error.hidden = false;
  } else {
    showPhoto(file);
  }
});
removePhoto.addEventListener('click', () => { showPhoto(null); input.focus(); });

suggestions.forEach((button) => button.addEventListener('click', () => {
  input.value = button.dataset.question;
  input.setCustomValidity('');
  input.focus();
}));

clear.addEventListener('click', () => {
  assistantResponses.length = 0;
  conversationHistory.length = 0;
  conversationSummary = '';
  messages.replaceChildren();
  showPhoto(null);
  addMessage('assistant', `Hi! I can help with ${productName}. What would you like to know?`);
  input.value = '';
  input.setCustomValidity('');
  error.hidden = true;
  input.focus();
});

async function checkConfiguration() {
  try {
    const response = await fetch('/health', { signal: AbortSignal.timeout(5000) });
    if (!response.ok) throw new Error();
    const health = await response.json();
    memoryLimits = health.memory_limits;
    productName = health.product_name || 'our product';
    uploadLimits = health.image_upload && health.image_upload.enabled ? health.image_upload : null;
    attach.hidden = !uploadLimits;
    document.querySelector('.description').textContent = `Ask about ${productName}` +
      (uploadLimits ? ', or attach a photo or screenshot of what you need help with' : '') +
      '. Answers use the selected knowledge and show supporting sources.';
    const welcome = document.querySelector('#welcome');
    if (welcome) welcome.textContent = `Hi! I can help with ${productName}. What would you like to know?`;
    idleStatus = health.configured ? 'Ready for a question' : 'Setup needed';
    if (health.configured && health.rag_ready === false) {
      idleStatus = 'Knowledge setup needed';
      error.textContent = 'The knowledge index needs setup or refresh. See the README for ingestion instructions.';
      error.hidden = false;
    }
    if (!health.configured) {
      error.textContent = 'Add your provider API key to .env and restart the server to begin.';
      error.hidden = false;
    }
  } catch {
    idleStatus = 'Server unavailable';
  }
  if (!busy) status.textContent = idleStatus;
}

async function loadCustomers() {
  const response = await fetch('/dev/customers', { signal: AbortSignal.timeout(5000) });
  if (response.status === 404) return;
  identity.hidden = false;
  if (!response.ok) {
    customerSelect.disabled = true;
    customerSelect.options[0].textContent = 'Order database offline';
    return;
  }
  const data = await response.json();
  for (const customer of data.customers) customerSelect.add(new Option(customer.display_name, customer.handle));
  customerSelect.value = data.current || '';
}

customerSelect.addEventListener('change', async () => {
  const handle = customerSelect.value;
  const response = await fetch('/dev/session', handle
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ handle }) }
    : { method: 'DELETE' });
  if (!response.ok) {
    error.textContent = 'Could not switch the demo customer. Is the order database running?';
    error.hidden = false;
  }
  status.textContent = handle ? `Signed in as ${customerSelect.selectedOptions[0].textContent}` : idleStatus;
});

const configurationReady = checkConfiguration();
loadCustomers().catch(() => {});
