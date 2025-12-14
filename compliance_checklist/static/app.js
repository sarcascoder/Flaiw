const form = document.getElementById('ask-form');
const input = document.getElementById('query');
const statusEl = document.getElementById('status');
const results = document.getElementById('results');
const docList = document.getElementById('doc-list');
const actsWrap = document.getElementById('actsWrap');
const actsChips = document.getElementById('actsChips');
const actsRaw = document.getElementById('actsRaw');
const firstActsWrap = document.getElementById('firstActsWrap');
const firstActsChips = document.getElementById('firstActsChips');

function setBusy(b){
  statusEl.classList.toggle('hidden', !b);
  statusEl.textContent = b ? 'Processing…' : '';
}

function renderItems(items){
  docList.innerHTML = '';
  if(!items || !items.length){
    docList.innerHTML = '<li>No document requirements extracted.</li>';
    return;
  }
  for(const it of items){
    const li = document.createElement('li');
    const parts = [];
    if(it.document) parts.push(`<strong>${it.document}</strong>`);
    if(it.ref) parts.push(`<small>ref: ${it.ref}</small>`);
    if(it.source) parts.push(`<small>source: ${it.source}</small>`);
    if(it.notes) parts.push(`<small>${it.notes}</small>`);
    li.innerHTML = parts.join(' — ');
    docList.appendChild(li);
  }
}

form.addEventListener('submit', async (e)=>{
  e.preventDefault();
  const query = input.value.trim();
  if(!query) return;
  setBusy(true);
  results.classList.add('hidden');
  if(actsWrap) actsWrap.classList.add('hidden');
  if(firstActsWrap) firstActsWrap.classList.add('hidden');
  try{
    const resp = await fetch('/api/ask', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({query})});
    const data = await resp.json();
    if(!resp.ok) throw new Error(data.error || 'Request failed');
    // render acts chips + raw
    if(actsChips){ actsChips.innerHTML = ''; }
    if(Array.isArray(data.acts) && data.acts.length && actsWrap && actsChips){
      for(const a of data.acts){
        const chip = document.createElement('div');
        chip.className = 'chip';
        chip.textContent = a;
        actsChips.appendChild(chip);
      }
      actsWrap.classList.remove('hidden');
    }
    if(actsRaw){ actsRaw.textContent = data.acts_raw || ''; }
    const actsMeta = document.getElementById('actsMeta');
    if(actsMeta){
      const src = data.acts_prompt_used || '';
      actsMeta.textContent = src ? `(source: ${src})` : '';
    }
    // render first model hit acts only
    if(firstActsChips){ firstActsChips.innerHTML = ''; }
    if(Array.isArray(data.acts_first_hit) && data.acts_first_hit.length && firstActsWrap && firstActsChips){
      for(const a of data.acts_first_hit){
        const chip = document.createElement('div');
        chip.className = 'chip';
        chip.textContent = a;
        firstActsChips.appendChild(chip);
      }
      firstActsWrap.classList.remove('hidden');
    }
    renderItems(data.items);
    results.classList.remove('hidden');
  }catch(err){
    docList.innerHTML = `<li style="color:#ff9393">${err.message}</li>`;
    results.classList.remove('hidden');
  }finally{
    setBusy(false);
  }
});
