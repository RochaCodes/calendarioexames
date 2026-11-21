// Interface do calendário de exames. Fala com interface.py; a verificação é sempre a do checker.py.
"use strict";

const S = {
  inst: null,          // instância (UCs, dias, bloqueios) devolvida pelo servidor
  marcacoes: [],       // [{uc, data: "aaaa-mm-dd", turno: 1|2}]
  rel: null,           // relatório do checker para as marcações atuais
  regras: null,        // catálogo de docs/regras.md
  feedback: { pessoa: "", regras: {}, decisoes: {}, emFalta: {}, calendarios: [] },
  origem: "",
  historico: [],
  selecionada: null,   // nome da UC aberta no painel de detalhe
  foco: null,          // índice da violação destacada
  opiniao: null,
  porUc: {},           // nome -> {hard: [violações], soft: [violações]}
  cplex: false,
  exemplos: null,      // saida/exemplos.json (perguntas que distinguem leituras)
  pontos: null,        // estado de cada ponto de variação
};

const $ = (s) => document.querySelector(s);
const NOME_TURNO = { 1: "Manhã", 2: "Tarde" };
const NOME_CURTO = {
  R1_UmExame: "Nº de exames", R2_Disponivel: "Ano indisponível", R3_DiaFixo: "Dia fixo",
  R4_AnosSeguidos: "Anos seguidos no mesmo dia", S1_DiaSeguido: "Dias seguidos", S2_Ordem: "Ordem",
  S4_DescansoCurto: "Tarde → manhã", S5_TurnoUnico: "Turno partilhado",
};
const DIAS = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];

// ---------------------------------------------------------------- utilitários

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function dataLocal(iso) {
  const [a, m, d] = iso.split("-").map(Number);
  return new Date(a, m - 1, d);
}

function fmtData(iso, comDia = true) {
  if (!iso) return "—";
  const d = dataLocal(iso);
  const dm = `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`;
  return comDia ? `${DIAS[d.getDay()].slice(0, 3)} ${dm}` : `${dm}/${d.getFullYear()}`;
}

function uc(nome) {
  return S.inst?.ucs.find((u) => u.nome === nome) || null;
}

function regraInfo(id) {
  return S.regras?.regras.find((r) => r.id === id) || { id, texto: id, tipo: "", decisoes: [] };
}

async function api(caminho, opcoes = {}) {
  const r = await fetch(caminho, opcoes);
  const tipo = r.headers.get("Content-Type") || "";
  if (!tipo.includes("application/json")) {
    if (!r.ok) throw new Error(`O servidor respondeu ${r.status}.`);
    return r;
  }
  const dados = await r.json();
  if (dados.erros && !r.ok) throw Object.assign(new Error(dados.erros.join("\n")), { erros: dados.erros });
  return dados;
}

function postJson(caminho, corpo) {
  return api(caminho, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
}

function mensagem(texto, tipo = "info", lista = null, duracao = 6000) {
  const el = document.createElement("div");
  el.className = `mensagem ${tipo}`;
  el.innerHTML = `<button type="button" class="fechar" aria-label="Fechar">×</button>${esc(texto)}`
    + (lista && lista.length ? `<ul>${lista.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>` : "");
  el.querySelector(".fechar").onclick = () => el.remove();
  $("#mensagens").appendChild(el);
  if (duracao && tipo !== "erro") setTimeout(() => el.remove(), duracao);
}

async function ocupado(texto, fn) {
  $("#ocupado-texto").textContent = texto;
  $("#ocupado").hidden = false;
  try { return await fn(); } finally { $("#ocupado").hidden = true; }
}

function descarregar(nome, conteudo, tipo) {
  const blob = conteudo instanceof Blob ? conteudo : new Blob([conteudo], { type: tipo });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = nome;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
}

function guardarLocal(chave, valor) {
  try { localStorage.setItem(chave, JSON.stringify(valor)); } catch { /* sem armazenamento: não faz mal */ }
}
function lerLocal(chave) {
  try { return JSON.parse(localStorage.getItem(chave) || "null"); } catch { return null; }
}

// ---------------------------------------------------------------- arranque

async function arrancar() {
  try {
    const [estado, regras, feedback] = await Promise.all([api("/api/estado"), api("/api/regras"), api("/api/feedback")]);
    S.regras = regras;
    S.cplex = estado.cplex;
    S.feedback = Object.assign(S.feedback, feedback || {});
    $("#btn-exemplo").hidden = !estado.exemplo;
    $("#btn-ultimo").hidden = !estado.ultimo;
    atualizarBotaoGerar();
    if (estado.instancia) {
      definirInstancia(estado.instancia);
      const guardado = lerLocal("calendario");
      if (guardado && guardado.ficheiro === estado.instancia.nome && Array.isArray(guardado.marcacoes)) {
        S.marcacoes = guardado.marcacoes;
        S.origem = guardado.origem || "continuado";
      }
      await verificar();
    } else {
      $("#inicio").hidden = false;
    }
  } catch (e) {
    mensagem("Não consegui falar com o servidor. A janela do interface.py está aberta?", "erro");
  }
  ligarEventos();
}

function atualizarBotaoGerar() {
  const b = $("#btn-gerar");
  b.disabled = !S.cplex;
  b.title = S.cplex ? "Pedir ao CPLEX o melhor calendário possível"
    : "O CPLEX não está instalado neste computador. Usa a “Sugestão rápida” ou abre um mapa gerado noutro computador.";
  // Sem CPLEX, a sugestão rápida passa a ser o botão principal.
  $("#btn-sugestao").classList.toggle("btn-principal", !S.cplex);
}

async function sugestao() {
  if (S.marcacoes.length) confirmarSubstituir();
  const r = await ocupado("A preparar uma sugestão de calendário…", () => api("/api/sugestao", { method: "POST" }));
  if (r.erros) return mensagem("Não foi possível gerar a sugestão:", "erro", r.erros);
  await mudar(() => { S.marcacoes = r.marcacoes; }, "sugestão rápida (sem CPLEX)");
  if (!S.rel?.viavel) {
    mensagem("A sugestão ainda tem problemas obrigatórios. Pode não haver solução com estes dados, "
      + "ou a sugestão rápida não a encontrou (o CPLEX consegue dizer com certeza).", "erro");
  } else {
    mensagem("Sugestão gerada. Cumpre as regras obrigatórias, mas pode não ser o melhor calendário possível.", "ok");
  }
}

function definirInstancia(inst) {
  S.inst = inst;
  $("#inicio").hidden = true;
  $("#app").hidden = false;
  $("#acoes").hidden = false;
  $("#opt-sexta").checked = inst.sextaSegunda;
  const dias = inst.dias;
  $("#info-ficheiro").textContent =
    `${inst.nome} · ${inst.ucs.filter((u) => u.exame).length} exames · época de ${fmtData(dias[0].data, false)} a ${fmtData(dias[dias.length - 1].data, false)} (${dias.length} dias úteis)`;
  const filtro = $("#filtro-ano");
  filtro.innerHTML = `<option value="">todos</option>` + Array.from({ length: inst.anos }, (_, i) => `<option value="${i + 1}">${i + 1}.º ano</option>`).join("");
  if (inst.avisos.length) mensagem(`Avisos ao ler ${inst.nome}:`, "info", inst.avisos, 12000);
}

// ---------------------------------------------------------------- ações principais

async function abrirExcel(ficheiro) {
  if (!ficheiro) return;
  const r = await ocupado("A ler o Excel…", () => api(`/api/excel?sextaSegunda=${$("#opt-sexta").checked ? 1 : 0}`, {
    method: "POST", headers: { "X-Nome-Ficheiro": encodeURIComponent(ficheiro.name) }, body: ficheiro,
  }));
  aposAbrir(r);
}

async function abrirExemplo() {
  aposAbrir(await ocupado("A ler o exemplo…", () => api("/api/exemplo", { method: "POST" })));
}

function aposAbrir(r) {
  if (r.erros) {
    mensagem("O Excel tem problemas que é preciso corrigir antes de continuar:", "erro", r.erros);
    return;
  }
  definirInstancia(r.instancia);
  S.historico = [];
  S.selecionada = null;
  S.foco = null;
  // Começa com os dias fixos já marcados; o resto fica "por marcar".
  const bloq = new Set(r.instancia.bloqueados.map((x) => `${x.ano}|${x.data}|${x.turno}`));
  S.marcacoes = r.instancia.ucs.filter((u) => u.exame && u.diaFixo)
    .map((u) => ({ uc: u.nome, data: u.diaFixo, turno: bloq.has(`${u.ano}|${u.diaFixo}|1`) ? 2 : 1 }));
  S.origem = "marcação à mão";
  verificar();
}

async function abrirMapa(ficheiro) {
  if (!ficheiro) return;
  const texto = await ficheiro.text();
  const r = await api("/api/mapa", { method: "POST", headers: { "X-Nome-Ficheiro": encodeURIComponent(ficheiro.name) }, body: texto });
  if (r.erros) return mensagem(`Não consegui ler ${ficheiro.name}:`, "erro", r.erros);
  mudar(() => { S.marcacoes = r.marcacoes; }, `ficheiro ${ficheiro.name}`);
  mensagem(`Abri ${r.marcacoes.length} exames de ${ficheiro.name}.`, "ok");
}

async function abrirUltimo() {
  const r = await api("/api/ultimo");
  if (r.erros) return mensagem(r.erros.join(" "), "erro");
  mudar(() => { S.marcacoes = r.marcacoes; }, "último calendário gerado");
}

async function gerar() {
  if (S.marcacoes.length && !confirmarSubstituir()) return;
  const r = await ocupado("O CPLEX está a gerar o calendário… (pode demorar um pouco)", () => api("/api/gerar", { method: "POST" }));
  if (r.erros) return mensagem("Não foi possível gerar:", "erro", r.erros);
  if (r.semSolucao) {
    return mensagem("Não há nenhum calendário que cumpra todas as regras obrigatórias com estes dados. "
      + "Restrições em conflito:", "erro", r.conflito.length ? r.conflito : ["(o CPLEX não indicou quais)"]);
  }
  mudar(() => { S.marcacoes = r.marcacoes; }, "gerado pelo CPLEX");
  mensagem("Calendário gerado.", "ok");
}

function confirmarSubstituir() {
  // Sem diálogos do browser: o "Desfazer" recupera o calendário anterior.
  mensagem("O calendário anterior foi substituído. Usa “Desfazer” para voltar a ele.", "info");
  return true;
}

function mudar(fn, origem = null) {
  S.historico.push({ marcacoes: JSON.parse(JSON.stringify(S.marcacoes)), origem: S.origem });
  if (S.historico.length > 100) S.historico.shift();
  fn();
  if (origem) S.origem = origem;
  else if (!/alterado|à mão/.test(S.origem)) S.origem = `${S.origem || "calendário"} (alterado à mão)`;
  S.foco = null;
  return verificar();
}

function desfazer() {
  const ant = S.historico.pop();
  if (!ant) return;
  S.marcacoes = ant.marcacoes;
  S.origem = ant.origem;
  S.foco = null;
  verificar();
}

let pedidoVerificar = 0;
async function verificar() {
  const n = ++pedidoVerificar;
  guardarLocal("calendario", { ficheiro: S.inst?.nome, marcacoes: S.marcacoes, origem: S.origem });
  try {
    const rel = await postJson("/api/verificar", { marcacoes: S.marcacoes });
    if (n !== pedidoVerificar) return; // chegou uma resposta mais recente
    S.rel = rel;
    S.porUc = {};
    rel.violacoes.forEach((v, i) => {
      v.indice = i;
      for (const nome of v.ucs) {
        const e = (S.porUc[nome] ||= { hard: [], soft: [] });
        (v.hard ? e.hard : e.soft).push(v);
      }
    });
  } catch (e) {
    mensagem(`Erro ao verificar: ${e.message}`, "erro");
  }
  desenhar();
}

// ---------------------------------------------------------------- desenho

function desenhar() {
  if (!S.inst) return;
  $("#btn-desfazer").disabled = !S.historico.length;
  document.body.classList.toggle("com-foco", S.foco !== null);
  $("#btn-limpar-foco").hidden = S.foco === null;
  desenharResumo();
  desenharEspera();
  desenharGrelha();
  desenharProblemas();
  desenharDetalhe();
  desenharOpinioes();
  if (!$("#sep-ucs").hidden) desenharUcs();
  if (!$("#sep-regras").hidden) desenharRegras();
  if (!$("#sep-perguntas").hidden) desenharPerguntas();
}

function desenharResumo() {
  const rel = S.rel;
  if (!rel) return;
  const nHard = rel.violacoes.filter((v) => v.hard).length;
  const nSoft = rel.violacoes.filter((v) => !v.hard).length;
  const comExame = S.inst.ucs.filter((u) => u.exame).length;
  const marcadas = new Set(S.marcacoes.map((m) => m.uc).filter((n) => uc(n)?.exame)).size;
  const esp = Object.entries(rel.espacamento).map(([a, d]) => `${a}.º ${d}d`).join(" · ") || "—";
  $("#resumo").innerHTML = `
    <div class="resumo-bloco ${nHard ? "mau" : "bom"}">
      <div class="valor">${nHard ? `${nHard} problema${nHard > 1 ? "s" : ""} obrigatório${nHard > 1 ? "s" : ""}` : "Cumpre as regras obrigatórias"}</div>
      <div class="rotulo">${nHard ? "Este calendário não pode ser usado assim." : "Nenhuma regra obrigatória é violada."}</div>
    </div>
    <div class="resumo-bloco ${nSoft ? "aviso" : ""}">
      <div class="valor">${nSoft}</div>
      <div class="rotulo">preferências não cumpridas (penalização total ${rel.objetivo}; quanto menor, melhor)</div>
    </div>
    <div class="resumo-bloco">
      <div class="valor">${marcadas} / ${comExame}</div>
      <div class="rotulo">exames marcados · origem: ${esc(S.origem || "—")}</div>
    </div>
    <div class="resumo-bloco">
      <div class="valor" style="font-size:1.05rem">${esc(esp)}</div>
      <div class="rotulo">menor distância entre exames do mesmo ano (dias)</div>
    </div>`;
}

function classeFicha(nome) {
  const e = S.porUc[nome];
  if (e?.hard.length) return "hard";
  if (e?.soft.length) return "soft";
  return "";
}

function fichaHtml(nome, indice, comAno = false) {
  const u = uc(nome);
  const e = S.porUc[nome];
  const emFoco = S.foco !== null && S.rel?.violacoes[S.foco]?.ucs.includes(nome);
  const dicas = [];
  if (u) dicas.push(`${u.ano}.º ano`);
  if (u?.diaFixo) dicas.push(`dia fixo ${fmtData(u.diaFixo)}`);
  if (e) dicas.push(...e.hard.map((v) => "✖ " + v.descricao), ...e.soft.map((v) => "△ " + v.descricao));
  return `<span class="ficha ${classeFicha(nome)} ${S.selecionada === nome ? "selecionada" : ""} ${emFoco ? "em-foco" : ""}"
      draggable="true" data-uc="${esc(nome)}" ${indice !== null ? `data-indice="${indice}"` : ""} title="${esc(dicas.join("\n"))}" tabindex="0">
      ${u?.diaFixo ? "📌" : ""}${esc(nome)}${comAno && u ? `<span class="ano">${u.ano}.º</span>` : ""}</span>`;
}

function desenharEspera() {
  const marcadas = new Set(S.marcacoes.map((m) => m.uc));
  const porMarcar = S.inst.ucs.filter((u) => u.exame && !marcadas.has(u.nome));
  const dias = new Set(S.inst.dias.map((d) => d.data));
  const estranhas = S.marcacoes.map((m, i) => ({ m, i })).filter(({ m }) => !uc(m.uc) || !uc(m.uc).exame);
  let h = `<span class="espera-titulo">${porMarcar.length ? `Por marcar (${porMarcar.length}) — arrasta para o calendário:` : "Todos os exames estão marcados. Arrasta um exame para aqui para o retirar."}</span>`;
  h += porMarcar.map((u) => fichaHtml(u.nome, null, true)).join("");
  if (estranhas.length) {
    h += `<span class="espera-titulo" style="margin-left:1rem">Não deviam estar marcadas:</span>`
      + estranhas.map(({ m, i }) => fichaHtml(m.uc, i, true)).join("");
  }
  const fora = S.marcacoes.map((m, i) => ({ m, i })).filter(({ m }) => uc(m.uc)?.exame && !dias.has(m.data));
  if (fora.length) {
    h += `<span class="espera-titulo" style="margin-left:1rem">Fora da época:</span>`
      + fora.map(({ m, i }) => fichaHtml(m.uc, i, true) + `<span class="dica">${fmtData(m.data)}</span>`).join("");
  }
  $("#tabuleiro-espera").innerHTML = h;
}

function desenharGrelha() {
  const inst = S.inst;
  const anos = Array.from({ length: inst.anos }, (_, i) => i + 1);
  const bloq = new Map(inst.bloqueados.map((b) => [`${b.ano}|${b.data}|${b.turno}`, b.nota]));
  const celulas = new Map();
  S.marcacoes.forEach((m, i) => {
    const u = uc(m.uc);
    if (!u || !u.exame) return;
    const k = `${u.ano}|${m.data}|${m.turno}`;
    if (!celulas.has(k)) celulas.set(k, []);
    celulas.get(k).push(i);
  });
  const soProblemas = $("#opt-so-problemas").checked;
  const diasComProblema = new Set();
  if (soProblemas) {
    S.marcacoes.forEach((m) => { if (classeFicha(m.uc)) diasComProblema.add(m.data); });
  }

  let h = `<thead><tr><th class="col-dia">Dia</th><th class="col-turno">Turno</th>${anos.map((a) => `<th>${a}.º ano</th>`).join("")}</tr></thead><tbody>`;
  let semanaAtual = null;
  for (const d of inst.dias) {
    if (soProblemas && !diasComProblema.has(d.data)) continue;
    const dt = dataLocal(d.data);
    const segunda = new Date(dt); segunda.setDate(dt.getDate() - ((dt.getDay() + 6) % 7));
    const chaveSemana = segunda.toDateString();
    if (chaveSemana !== semanaAtual) {
      semanaAtual = chaveSemana;
      h += `<tr class="semana"><th colspan="${2 + anos.length}">Semana de ${String(segunda.getDate()).padStart(2, "0")}/${String(segunda.getMonth() + 1).padStart(2, "0")}</th></tr>`;
    }
    for (const t of [1, 2]) {
      h += `<tr class="${t === 2 ? "tarde" : ""}">`;
      if (t === 1) {
        h += `<th class="col-dia" rowspan="2">${DIAS[dt.getDay()][0].toUpperCase() + DIAS[dt.getDay()].slice(1)}<span class="data">${fmtData(d.data, false)}</span></th>`;
      }
      h += `<td class="col-turno">${NOME_TURNO[t]}</td>`;
      for (const a of anos) {
        const k = `${a}|${d.data}|${t}`;
        const nota = bloq.get(k);
        const fichas = (celulas.get(k) || []).map((i) => fichaHtml(S.marcacoes[i].uc, i)).join("");
        h += `<td class="celula ${nota !== undefined ? "bloqueado" : ""}" data-ano="${a}" data-data="${d.data}" data-turno="${t}"
               ${nota !== undefined ? `title="${esc(`O ${a}.º ano não pode ter exames aqui${nota ? ": " + nota : ""}`)}"` : ""}>${fichas}</td>`;
      }
      h += `</tr>`;
    }
  }
  if (soProblemas && !diasComProblema.size) {
    h += `<tr><td colspan="${2 + anos.length}" class="dica" style="padding:1rem">Nenhum dia com problemas.</td></tr>`;
  }
  $("#grelha").innerHTML = h + "</tbody>";
}

const LIMITE_LISTA = 6;
const expandidas = new Set();

function desenharProblemas() {
  const rel = S.rel;
  if (!rel) return;
  const grupos = [...rel.regrasHard, ...rel.regrasSoft].filter((r) => r !== "S3_Espacamento");
  let h = "";
  for (const id of grupos) {
    const vs = rel.violacoes.filter((v) => v.regra === id);
    const info = regraInfo(id);
    const hard = rel.regrasHard.includes(id);
    const cont = vs.length ? `<span class="contagem ${hard ? "hard" : "soft"}">${vs.length}</span>` : `<span class="contagem ok">ok</span>`;
    const mostrar = expandidas.has(id) ? vs : vs.slice(0, LIMITE_LISTA);
    h += `<div class="regra-grupo">
      <div class="regra-cab"><span class="regra-nome">${esc(info.texto)}</span>${cont}</div>
      <div class="regra-id">${esc(id)} · ${hard ? "obrigatória" : `preferência, peso ${rel.pesos[id]}`}</div>`;
    if (vs.length) {
      h += `<ul class="violacoes">${mostrar.map((v) => `<li data-violacao="${v.indice}" class="${S.foco === v.indice ? "ativa" : ""}">${esc(v.descricao)}${v.custo > 1 ? ` <span class="custo">(conta ${v.custo}×)</span>` : ""}</li>`).join("")}</ul>`;
      if (vs.length > LIMITE_LISTA) {
        h += `<button type="button" class="mais" data-expandir="${esc(id)}">${expandidas.has(id) ? "mostrar menos" : `mostrar todos (${vs.length})`}</button>`;
      }
    }
    if (info.decisoes?.length || info.fonte) {
      h += `<details class="porque"><summary>Porquê esta regra?</summary>
        ${info.fonte ? `<div class="dica">Fonte: ${esc(nomeFontes(info.fonte))}</div>` : ""}
        ${(info.decisoes || []).map((d) => `<div class="decisao"><strong>${d}.</strong> ${esc(S.regras.decisoes[d] || "")}</div>`).join("")}
      </details>`;
    }
    h += `</div>`;
  }
  const s3 = regraInfo("S3_Espacamento");
  const esp = Object.entries(rel.espacamento).map(([a, d]) => `${a}.º ano: ${d} dia${d === 1 ? "" : "s"}`);
  h += `<div class="regra-grupo"><div class="regra-cab"><span class="regra-nome">${esc(s3.texto)}</span></div>
    <div class="regra-id">S3_Espacamento · preferência (recompensa), peso ${rel.pesos.S3_Espacamento}</div>
    <div class="dica">${esp.length ? esc(esp.join(" · ")) : "Nenhum ano tem dois exames."}</div></div>`;
  $("#problemas").innerHTML = h;
}

function nomeFontes(fonte) {
  const f = S.regras?.fontes || {};
  return fonte.replace(/\[(\w)\]/g, (m, k) => (f[k] ? `${m} ${f[k].split(":")[0]}` : m));
}

function desenharDetalhe() {
  const el = $("#detalhe");
  const nome = S.selecionada;
  const u = nome && uc(nome);
  if (!u) { el.hidden = true; return; }
  const ms = S.marcacoes.map((m, i) => ({ m, i })).filter(({ m }) => m.uc === nome);
  const atual = ms[0]?.m;
  const e = S.porUc[nome] || { hard: [], soft: [] };
  const opcoesDia = S.inst.dias.map((d) => `<option value="${d.data}" ${atual?.data === d.data ? "selected" : ""}>${fmtData(d.data)}</option>`).join("");
  el.hidden = false;
  el.innerHTML = `
    <div class="detalhe-cab"><h3>${esc(nome)}</h3><button type="button" class="btn btn-pequeno" data-acao="fechar-detalhe">Fechar</button></div>
    <dl>
      <dt>Ano</dt><dd>${u.ano}.º</dd>
      <dt>Exame final</dt><dd>${u.exame ? "sim" : "não"}</dd>
      <dt>Dia fixo</dt><dd>${u.diaFixo ? fmtData(u.diaFixo) : "não tem"}</dd>
      <dt>Última avaliação</dt><dd>${u.ultimaAval ? fmtData(u.ultimaAval) : "sem data"}</dd>
      <dt>Marcado para</dt><dd>${atual ? `${fmtData(atual.data)}, ${NOME_TURNO[atual.turno].toLowerCase()}` : "por marcar"}${ms.length > 1 ? ` <span class="etiqueta hard">${ms.length} marcações</span>` : ""}</dd>
      <dt>Linha no Excel</dt><dd>${u.linha || "—"}</dd>
    </dl>
    ${u.exame ? `<div class="mover">
      <select id="det-dia" aria-label="Dia">${atual ? "" : `<option value="">escolher dia…</option>`}${opcoesDia}</select>
      <select id="det-turno" aria-label="Turno"><option value="1" ${atual?.turno === 1 ? "selected" : ""}>Manhã</option><option value="2" ${atual?.turno === 2 ? "selected" : ""}>Tarde</option></select>
      <button type="button" class="btn btn-pequeno btn-principal" data-acao="det-mover">${atual ? "Mudar" : "Marcar"}</button>
      ${atual ? `<button type="button" class="btn btn-pequeno" data-acao="det-retirar">Retirar</button>` : ""}
    </div>` : ""}
    ${e.hard.length || e.soft.length ? `<strong style="font-size:.9rem">Problemas com este exame</strong><ul>
      ${e.hard.map((v) => `<li class="hard">${esc(regraInfo(v.regra).texto)}: ${esc(v.descricao)}</li>`).join("")}
      ${e.soft.map((v) => `<li class="soft">${esc(regraInfo(v.regra).texto)}: ${esc(v.descricao)}</li>`).join("")}
    </ul>` : `<div class="dica">Sem problemas.</div>`}`;
}

function desenharOpinioes() {
  const lista = S.feedback.calendarios || [];
  document.querySelectorAll("#opiniao-escolhas .escolha").forEach((b) => b.classList.toggle("ativa", b.dataset.opiniao === S.opiniao));
  $("#opinioes").innerHTML = lista.length
    ? `<strong>Opiniões registadas (${lista.length})</strong>` + lista.slice().reverse().slice(0, 5).map((o) =>
      `<div class="op">${esc(new Date(o.quando).toLocaleString("pt-PT"))} · <strong>${esc({ sim: "Sim", nao: "Não", "com-alteracoes": "Com alterações" }[o.aceite] || o.aceite)}</strong>
       · ${esc(o.origem)} · ${o.problemasObrigatorios} obrig., ${o.preferencias} pref.${o.comentario ? `<br>“${esc(o.comentario)}”` : ""}</div>`).join("")
    : "";
}

function desenharUcs() {
  const filtroAno = $("#filtro-ano").value;
  const txt = $("#filtro-texto").value.trim().toLowerCase();
  const ucs = S.inst.ucs.filter((u) => (!filtroAno || String(u.ano) === filtroAno) && (!txt || u.nome.toLowerCase().includes(txt)));
  const opcoesDia = (sel) => `<option value="">—</option>` + S.inst.dias.map((d) => `<option value="${d.data}" ${sel === d.data ? "selected" : ""}>${fmtData(d.data)}</option>`).join("");
  let h = `<thead><tr><th>UC</th><th>Ano</th><th>Exame</th><th>Dia fixo</th><th>Última avaliação</th><th>Dia marcado</th><th>Turno</th><th>Problemas</th></tr></thead><tbody>`;
  for (const u of ucs) {
    const m = S.marcacoes.find((x) => x.uc === u.nome);
    const e = S.porUc[u.nome] || { hard: [], soft: [] };
    const porRegra = new Map();
    for (const v of [...e.hard, ...e.soft]) {
      if (!porRegra.has(v.regra)) porRegra.set(v.regra, []);
      porRegra.get(v.regra).push(v);
    }
    const etiquetas = [...porRegra].map(([regra, vs]) =>
      `<span class="etiqueta ${vs[0].hard ? "hard" : "soft"}" title="${esc(vs.map((v) => v.descricao).join("\n"))}">${esc(NOME_CURTO[regra] || regra)}${vs.length > 1 ? ` ×${vs.length}` : ""}</span>`).join("");
    h += `<tr class="${u.exame ? "" : "sem-exame"}">
      <td><a href="#" data-ver-uc="${esc(u.nome)}">${esc(u.nome)}</a></td><td>${u.ano}.º</td><td>${u.exame ? "sim" : "não"}</td>
      <td>${u.diaFixo ? fmtData(u.diaFixo) : "—"}</td><td>${u.ultimaAval ? fmtData(u.ultimaAval) : "—"}</td>
      <td>${u.exame ? `<select data-tab-dia="${esc(u.nome)}">${opcoesDia(m?.data)}</select>` : "—"}</td>
      <td>${u.exame ? `<select data-tab-turno="${esc(u.nome)}"><option value="1" ${m?.turno === 1 ? "selected" : ""}>Manhã</option><option value="2" ${m?.turno === 2 ? "selected" : ""}>Tarde</option></select>` : "—"}</td>
      <td class="problemas">${etiquetas || (u.exame && m ? '<span class="dica">nenhum</span>' : "")}</td></tr>`;
  }
  $("#tabela-ucs").innerHTML = h + "</tbody>";
}

const ROTULOS_AV = { certo: "Está certo", errado: "Não está certo", "nao-sei": "Não sei" };

function blocoAvaliacao(tipo, id, pergunta) {
  const fb = S.feedback[tipo]?.[id] || {};
  return `<div class="avaliacao" data-fb-tipo="${tipo}" data-fb-id="${esc(id)}">
    <div class="pergunta">${esc(pergunta)}</div>
    <div class="escolhas">${Object.entries(ROTULOS_AV).map(([k, r]) => `<button type="button" class="escolha ${fb.avaliacao === k ? "ativa" : ""}" data-av="${k}">${r}</button>`).join("")}</div>
    <textarea rows="2" placeholder="Comentário (como devia ser?)">${esc(fb.comentario || "")}</textarea>
  </div>`;
}

function desenharRegras() {
  if (!S.regras) return;
  $("#fb-pessoa").value = S.feedback.pessoa || "";
  const { regras, decisoes, emFalta } = S.regras;
  let h = "";
  for (const r of regras) {
    const hard = r.tipo === "hard";
    h += `<div class="cartao regra-cartao">
      <h3>${esc(r.texto)} <span class="tipo ${hard ? "hard" : "soft"}">${hard ? "obrigatória" : `preferência · peso ${esc(r.peso)}`}</span></h3>
      <div class="meta">${esc(r.id)}${r.fonte ? ` · fonte: ${esc(nomeFontes(r.fonte))}` : ""}</div>
      ${blocoAvaliacao("regras", r.id, "A regra está bem descrita? É mesmo assim que se marcam os exames?")}
      ${r.decisoes.map((d) => `<div class="decisao-bloco"><div class="decisao-titulo">Decisão ${d}</div>
        <div>${esc(decisoes[d] || "")}</div>
        ${blocoAvaliacao("decisoes", d, "Esta interpretação está certa?")}</div>`).join("")}
    </div>`;
  }
  if (emFalta.length) {
    h += `<div class="cartao"><h2>Regras dos documentos que ainda não são verificadas</h2>
      <p>Estas regras aparecem nos documentos mas o gerador ainda não as tem. São importantes na prática?</p></div>`;
    emFalta.forEach((r, i) => {
      h += `<div class="cartao regra-cartao"><h3>${esc(r.regra)} <span class="tipo falta">ainda não verificada</span></h3>
        <div class="meta">fonte: ${esc(nomeFontes(r.fonte))}</div><div class="dica">${esc(r.nota)}</div>
        ${blocoAvaliacao("emFalta", String(i), "É importante incluir esta regra?")}</div>`;
    });
  }
  $("#lista-regras").innerHTML = h;
}

// ---------------------------------------------------------------- perguntas (exemplos que distinguem leituras)

async function carregarPerguntas() {
  const [ex, pontos] = await Promise.all([api("/api/exemplos"), api("/api/pontos")]);
  S.exemplos = ex && ex.exemplos ? ex : null;
  S.pontos = Array.isArray(pontos) ? pontos : [];
  desenharPerguntas();
}

async function carregarPontos() {
  S.pontos = await api("/api/pontos");
  desenharPerguntas();
}

async function gerarExemplos() {
  const r = await ocupado("A gerar as perguntas… (resolve o problema com cada leitura; pode demorar meio minuto)",
    () => api("/api/exemplos/gerar", { method: "POST" }));
  if (r.erros) return mensagem("Não foi possível gerar as perguntas:", "erro", r.erros);
  S.exemplos = r;
  desenharPerguntas();
  mensagem(`${r.exemplos.length} pergunta(s) gerada(s) com ${r.motor}.`, "ok");
}

const RESPOSTAS = { A: "Só o A", B: "Só o B", ambos: "Os dois servem", nenhum: "Nenhum serve" };
const CLASSE_ESTADO = { resolvido: "resolvido", "provável": "provavel", "indício": "indicio", "em conflito": "conflito", "em aberto": "aberto" };

function parCalendarios(e) {
  const muda = new Set(e.diferencas);
  const porDia = (cal) => cal.reduce((m, x) => ((m[x.data] ||= []).push(x), m), {});
  const a = porDia(e.calendario_A), b = porDia(e.calendario_B);
  const dias = [...new Set([...Object.keys(a), ...Object.keys(b)])].sort();
  const fichas = (xs) => (xs || []).map((x) =>
    `<span class="mini ${muda.has(x.uc) ? "muda" : ""}">${esc(x.uc)} <span class="dica">${x.ano ?? "?"}.º ${NOME_TURNO[x.turno][0]}</span></span>`).join("") || '<span class="dica">—</span>';
  return `<table class="par-calendarios"><thead><tr><th>Dia</th><th>Calendário A</th><th>Calendário B</th></tr></thead><tbody>
    ${dias.map((d) => {
      const difere = (a[d] || []).some((x) => muda.has(x.uc)) || (b[d] || []).some((x) => muda.has(x.uc));
      return `<tr class="${difere ? "difere" : ""}"><td class="dia">${fmtData(d)}</td><td>${fichas(a[d])}</td><td>${fichas(b[d])}</td></tr>`;
    }).join("")}</tbody></table>`;
}

function desenharPerguntas() {
  if (S.exemplos === null && S.pontos === null) { carregarPerguntas().catch(erroGeral); return; }
  const ex = S.exemplos;
  $("#exemplos-info").textContent = ex
    ? `Geradas a ${new Date(ex.gerado).toLocaleString("pt-PT")} com ${ex.motor}${ex.instancia ? ` para ${ex.instancia}` : ""}.`
    : "Ainda não há perguntas para este Excel.";
  const respostas = S.feedback.exemplos || {};
  let h = "";
  for (const e of ex?.exemplos || []) {
    const r = respostas[e.id] || {};
    const mais = (n, xs) => (n > xs.length ? ` (e mais ${n - xs.length})` : "");
    h += `<div class="cartao exemplo" data-exemplo="${esc(e.id)}">
      <div class="meta">${esc(e.ponto)} · ambiguidade</div>
      <h3>${esc(e.pergunta_ponto)}</h3>
      ${e.destaque_A.length ? `<div class="destaque"><strong>No calendário A:</strong> ${esc(e.destaque_A.join(" "))}${mais(e.n_destaque_A, e.destaque_A)}</div>` : ""}
      ${e.destaque_B.length ? `<div class="destaque"><strong>No calendário B:</strong> ${esc(e.destaque_B.join(" "))}${mais(e.n_destaque_B, e.destaque_B)}</div>` : ""}
      ${e.forcado ? `<p class="dica">Para mostrar a diferença, ${esc(e.forcado)}.</p>` : ""}
      ${parCalendarios(e)}
      <div class="pergunta"><strong>${esc(e.pergunta)}</strong></div>
      <div class="escolhas">${Object.entries(RESPOSTAS).map(([k, t]) => `<button type="button" class="escolha ${r.resposta === k ? "ativa" : ""}" data-resp="${k}">${t}</button>`).join("")}</div>
      <textarea rows="2" placeholder="Porquê? (por exemplo: “dois exames do mesmo ano no mesmo dia só se forem manhã e tarde”)">${esc(r.comentario || "")}</textarea>
      <details class="porque"><summary>O que está em causa</summary>
        <div class="decisao"><strong>A</strong> segue a leitura: ${esc(e.texto_A)}</div>
        <div class="decisao"><strong>B</strong> segue a leitura: ${esc(e.texto_B)}</div>
      </details>
    </div>`;
  }
  for (const s of ex?.sem_diferenca || []) {
    h += `<div class="cartao"><div class="meta">${esc(s.ponto)} · sem pergunta</div><strong>${esc(s.pergunta)}</strong><p class="dica">${esc(s.motivo)}</p></div>`;
  }
  $("#lista-exemplos").innerHTML = h;

  const pontos = S.pontos || [];
  $("#tabela-pontos").innerHTML = `<thead><tr><th>Ponto</th><th>Pergunta</th><th>Leitura atual</th><th>Estado</th><th>Leitura apoiada</th><th>Porquê</th></tr></thead><tbody>
    ${pontos.map((p) => {
      const atual = p.leituras.find((l) => l.id === p.atual);
      const apoiada = p.leituras.find((l) => l.id === p.estado.leitura);
      return `<tr><td>${esc(p.id)}</td><td style="white-space:normal;min-width:16rem">${esc(p.pergunta)}</td>
        <td style="white-space:normal;min-width:12rem">${esc(p.atual)}: ${esc(atual?.texto || "")}</td>
        <td><span class="estado ${CLASSE_ESTADO[p.estado.estado] || "aberto"}">${p.estado.aviso ? "⚠️ " : ""}${esc(p.estado.estado)}</span></td>
        <td style="white-space:normal;min-width:12rem">${apoiada ? `${esc(apoiada.id)}: ${esc(apoiada.texto)}` : "—"}</td>
        <td style="white-space:normal;min-width:14rem" class="dica">${esc(p.estado.porque)}${p.estado.aviso ? `<br><strong>${esc(p.estado.aviso)}</strong>` : ""}</td></tr>`;
    }).join("")}</tbody>`;
}

function responderExemplo(bloco, resposta, comentario) {
  const e = S.exemplos.exemplos.find((x) => x.id === bloco.dataset.exemplo);
  const r = ((S.feedback.exemplos ||= {})[e.id] ||= {});
  if (resposta !== undefined) r.resposta = r.resposta === resposta ? undefined : resposta;
  if (comentario !== undefined) r.comentario = comentario;
  Object.assign(r, { ponto: e.ponto, leitura_A: e.leitura_A, leitura_B: e.leitura_B, se_ambos: e.se_ambos,
    quando: new Date().toISOString(), instancia: S.exemplos.instancia || "" });
  bloco.querySelectorAll("[data-resp]").forEach((b) => b.classList.toggle("ativa", b.dataset.resp === r.resposta));
  // Só a mudança de resposta recarrega o estado (recarregar redesenha os cartões e tirava o foco ao comentário).
  guardarFeedback(resposta !== undefined ? () => carregarPontos().catch(erroGeral) : undefined);
}

// ---------------------------------------------------------------- feedback

let temporizadorFb = null;
function guardarFeedback(depois) {
  S.feedback.atualizado = new Date().toISOString();
  $("#fb-estado").textContent = "A guardar…";
  clearTimeout(temporizadorFb);
  temporizadorFb = setTimeout(async () => {
    try {
      await postJson("/api/feedback", S.feedback);
      $("#fb-estado").textContent = "Guardado.";
      if (typeof depois === "function") depois();
    } catch (e) {
      $("#fb-estado").textContent = "Não consegui guardar no servidor.";
    }
  }, 400);
}

function exportarFeedback() {
  const linhas = [["Tipo", "Id", "Texto", "Avaliação", "Comentário"]];
  const { regras, decisoes, emFalta } = S.regras;
  for (const r of regras) {
    const fb = S.feedback.regras[r.id] || {};
    linhas.push(["regra", r.id, r.texto, ROTULOS_AV[fb.avaliacao] || "", fb.comentario || ""]);
    for (const d of r.decisoes) {
      const fd = S.feedback.decisoes[d] || {};
      linhas.push(["decisão", d, decisoes[d] || "", ROTULOS_AV[fd.avaliacao] || "", fd.comentario || ""]);
    }
  }
  emFalta.forEach((r, i) => {
    const fb = S.feedback.emFalta[String(i)] || {};
    linhas.push(["regra em falta", String(i + 1), r.regra, ROTULOS_AV[fb.avaliacao] || "", fb.comentario || ""]);
  });
  for (const o of S.feedback.calendarios || []) {
    linhas.push(["calendário", o.quando, `${o.origem} (${o.problemasObrigatorios} obrig., ${o.preferencias} pref.)`, o.aceite, o.comentario || ""]);
  }
  const csv = "﻿" + linhas.map((l) => l.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(";")).join("\r\n");
  descarregar(`respostas-regras${S.feedback.pessoa ? "-" + S.feedback.pessoa.replace(/\W+/g, "_") : ""}.csv`, csv, "text/csv");
}

function registarOpiniao() {
  if (!S.opiniao) return mensagem("Escolhe primeiro Sim, Com alterações ou Não.", "info");
  const rel = S.rel;
  S.feedback.calendarios = S.feedback.calendarios || [];
  S.feedback.calendarios.push({
    quando: new Date().toISOString(),
    aceite: S.opiniao,
    comentario: $("#opiniao-texto").value.trim(),
    origem: S.origem,
    problemasObrigatorios: rel.violacoes.filter((v) => v.hard).length,
    preferencias: rel.violacoes.filter((v) => !v.hard).length,
    objetivo: rel.objetivo,
    marcacoes: JSON.parse(JSON.stringify(S.marcacoes)),
  });
  S.opiniao = null;
  $("#opiniao-texto").value = "";
  guardarFeedback();
  desenharOpinioes();
  mensagem("Opinião registada. Obrigado!", "ok");
}

// ---------------------------------------------------------------- exportar

function exportarCsv() {
  const ordem = S.marcacoes.slice().sort((a, b) => (a.data + a.turno + a.uc).localeCompare(b.data + b.turno + b.uc));
  const csv = "UC;Data;Turno\r\n" + ordem.map((m) => `${m.uc};${fmtData(m.data, false)};${NOME_TURNO[m.turno]}`).join("\r\n") + "\r\n";
  descarregar("calendario.csv", csv, "text/csv");
}

async function exportarExcel() {
  const r = await ocupado("A preparar o Excel…", () => fetch("/api/exportar", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ marcacoes: S.marcacoes }),
  }));
  if (!r.ok) return mensagem("Não consegui criar o Excel.", "erro");
  const nome = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "")?.[1] || "calendario.xlsx";
  descarregar(nome, await r.blob());
}

// ---------------------------------------------------------------- mover exames

function moverPara(nome, indice, data, turno) {
  mudar(() => {
    if (indice !== null && indice !== undefined && S.marcacoes[indice]) {
      S.marcacoes[indice] = { uc: nome, data, turno };
    } else {
      S.marcacoes.push({ uc: nome, data, turno });
    }
  });
}

function retirar(nome, indice) {
  mudar(() => {
    if (indice !== null && indice !== undefined) S.marcacoes.splice(indice, 1);
    else S.marcacoes = S.marcacoes.filter((m) => m.uc !== nome);
  });
}

let arrasto = null;

function ligarArrastar() {
  document.addEventListener("dragstart", (ev) => {
    const f = ev.target.closest?.(".ficha");
    if (!f) return;
    const indice = f.dataset.indice !== undefined ? Number(f.dataset.indice) : null;
    arrasto = { uc: f.dataset.uc, indice, ano: uc(f.dataset.uc)?.ano };
    ev.dataTransfer.effectAllowed = "move";
    ev.dataTransfer.setData("text/plain", f.dataset.uc);
    f.classList.add("a-arrastar");
    document.querySelectorAll("#grelha td.celula").forEach((td) =>
      td.classList.add(Number(td.dataset.ano) === arrasto.ano ? "alvo-valido" : "alvo-invalido"));
  });
  document.addEventListener("dragend", () => {
    arrasto = null;
    document.querySelectorAll(".a-arrastar").forEach((e) => e.classList.remove("a-arrastar"));
    document.querySelectorAll(".alvo-valido, .alvo-invalido, .alvo-sobre").forEach((e) => e.classList.remove("alvo-valido", "alvo-invalido", "alvo-sobre"));
    $("#tabuleiro-espera").classList.remove("alvo");
  });
  document.addEventListener("dragover", (ev) => {
    if (!arrasto) return;
    const td = ev.target.closest?.("#grelha td.celula");
    const espera = ev.target.closest?.("#tabuleiro-espera");
    document.querySelectorAll(".alvo-sobre").forEach((e) => e.classList.remove("alvo-sobre"));
    $("#tabuleiro-espera").classList.toggle("alvo", !!espera && arrasto.indice !== null);
    if (td && Number(td.dataset.ano) === arrasto.ano) {
      ev.preventDefault();
      td.classList.add("alvo-sobre");
    } else if (espera && arrasto.indice !== null) {
      ev.preventDefault();
    }
  });
  document.addEventListener("drop", (ev) => {
    if (!arrasto) return;
    const td = ev.target.closest?.("#grelha td.celula");
    const espera = ev.target.closest?.("#tabuleiro-espera");
    ev.preventDefault();
    const a = arrasto;
    if (td && Number(td.dataset.ano) === a.ano) {
      const atual = a.indice !== null ? S.marcacoes[a.indice] : null;
      if (!atual || atual.data !== td.dataset.data || atual.turno !== Number(td.dataset.turno)) {
        moverPara(a.uc, a.indice, td.dataset.data, Number(td.dataset.turno));
      }
    } else if (espera && a.indice !== null) {
      retirar(a.uc, a.indice);
    }
  });
}

// Arrastar o Excel para a janela
function ligarLargarFicheiro() {
  let contador = 0;
  window.addEventListener("dragenter", (ev) => {
    if (arrasto || !ev.dataTransfer?.types?.includes("Files")) return;
    contador++;
    document.body.classList.add("a-largar");
  });
  window.addEventListener("dragleave", () => {
    if (arrasto) return;
    contador = Math.max(0, contador - 1);
    if (!contador) document.body.classList.remove("a-largar");
  });
  window.addEventListener("dragover", (ev) => { if (!arrasto && ev.dataTransfer?.types?.includes("Files")) ev.preventDefault(); });
  window.addEventListener("drop", (ev) => {
    if (arrasto) return;
    const f = ev.dataTransfer?.files?.[0];
    contador = 0;
    document.body.classList.remove("a-largar");
    if (!f) return;
    ev.preventDefault();
    if (/\.xlsx$/i.test(f.name)) abrirExcel(f).catch(erroGeral);
    else if (/\.csv$/i.test(f.name) && S.inst) abrirMapa(f).catch(erroGeral);
    else mensagem("Larga um ficheiro .xlsx (UCs) ou .csv (calendário).", "info");
  });
}

function erroGeral(e) {
  mensagem(e.message || String(e), "erro", e.erros && e.erros.length > 1 ? e.erros : null);
}

// ---------------------------------------------------------------- eventos

function ligarEventos() {
  const acoes = {
    "abrir-excel": () => $("#ficheiro-excel").click(),
    "abrir-mapa": () => $("#ficheiro-mapa").click(),
    exemplo: abrirExemplo,
    ultimo: abrirUltimo,
    gerar,
    sugestao,
    desfazer,
    "exportar-csv": exportarCsv,
    "exportar-excel": exportarExcel,
    "exportar-feedback": exportarFeedback,
    "registar-opiniao": registarOpiniao,
    "gerar-exemplos": gerarExemplos,
    "limpar-foco": () => { S.foco = null; desenhar(); },
    "fechar-detalhe": () => { S.selecionada = null; desenhar(); },
    "det-mover": () => {
      const data = $("#det-dia").value;
      if (!data) return mensagem("Escolhe o dia.", "info");
      const i = S.marcacoes.findIndex((m) => m.uc === S.selecionada);
      moverPara(S.selecionada, i >= 0 ? i : null, data, Number($("#det-turno").value));
    },
    "det-retirar": () => retirar(S.selecionada, null),
  };

  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-acao]");
    if (b && acoes[b.dataset.acao]) {
      Promise.resolve(acoes[b.dataset.acao]()).catch(erroGeral);
      return;
    }
    const sep = ev.target.closest("[data-sep]");
    if (sep) {
      document.querySelectorAll("[data-sep]").forEach((x) => x.classList.toggle("ativo", x === sep));
      document.querySelectorAll(".sep").forEach((s) => { s.hidden = s.id !== `sep-${sep.dataset.sep}`; });
      desenhar();
      return;
    }
    const v = ev.target.closest("[data-violacao]");
    if (v) {
      const i = Number(v.dataset.violacao);
      S.foco = S.foco === i ? null : i;
      desenhar();
      if (S.foco !== null) document.querySelector(".ficha.em-foco")?.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    const exp = ev.target.closest("[data-expandir]");
    if (exp) {
      const id = exp.dataset.expandir;
      expandidas.has(id) ? expandidas.delete(id) : expandidas.add(id);
      desenharProblemas();
      return;
    }
    const verUc = ev.target.closest("[data-ver-uc]");
    if (verUc) {
      ev.preventDefault();
      S.selecionada = verUc.dataset.verUc;
      document.querySelector('[data-sep="calendario"]').click();
      return;
    }
    const f = ev.target.closest(".ficha");
    if (f) {
      S.selecionada = S.selecionada === f.dataset.uc ? null : f.dataset.uc;
      desenhar();
      return;
    }
    const op = ev.target.closest("[data-opiniao]");
    if (op) {
      S.opiniao = S.opiniao === op.dataset.opiniao ? null : op.dataset.opiniao;
      desenharOpinioes();
      return;
    }
    const resp = ev.target.closest(".exemplo [data-resp]");
    if (resp) {
      responderExemplo(resp.closest(".exemplo"), resp.dataset.resp);
      return;
    }
    const av = ev.target.closest(".avaliacao [data-av]");
    if (av) {
      const bloco = av.closest(".avaliacao");
      const { fbTipo, fbId } = bloco.dataset;
      const atual = (S.feedback[fbTipo] ||= {})[fbId] ||= {};
      atual.avaliacao = atual.avaliacao === av.dataset.av ? undefined : av.dataset.av;
      bloco.querySelectorAll("[data-av]").forEach((x) => x.classList.toggle("ativa", x.dataset.av === atual.avaliacao));
      guardarFeedback();
    }
  });

  document.addEventListener("keydown", (ev) => {
    const f = ev.target.closest?.(".ficha");
    if (f && (ev.key === "Enter" || ev.key === " ")) {
      ev.preventDefault();
      S.selecionada = f.dataset.uc;
      desenhar();
    }
    if ((ev.metaKey || ev.ctrlKey) && ev.key === "z" && !/INPUT|TEXTAREA|SELECT/.test(ev.target.tagName)) {
      ev.preventDefault();
      desfazer();
    }
    if (ev.key === "Escape") { S.foco = null; S.selecionada = null; desenhar(); }
  });

  document.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.matches(".exemplo textarea")) {
      responderExemplo(t.closest(".exemplo"), undefined, t.value);
    } else if (t.matches(".avaliacao textarea")) {
      const { fbTipo, fbId } = t.closest(".avaliacao").dataset;
      ((S.feedback[fbTipo] ||= {})[fbId] ||= {}).comentario = t.value;
      guardarFeedback();
    } else if (t.id === "fb-pessoa") {
      S.feedback.pessoa = t.value.trim();
      guardarFeedback();
    } else if (t.id === "filtro-texto") {
      desenharUcs();
    }
  });

  document.addEventListener("change", (ev) => {
    const t = ev.target;
    if (t.id === "ficheiro-excel") { abrirExcel(t.files[0]).catch(erroGeral); t.value = ""; }
    else if (t.id === "ficheiro-mapa") { abrirMapa(t.files[0]).catch(erroGeral); t.value = ""; }
    else if (t.id === "opt-so-problemas") desenharGrelha();
    else if (t.id === "filtro-ano") desenharUcs();
    else if (t.id === "opt-sexta") {
      api(`/api/opcoes?sextaSegunda=${t.checked ? 1 : 0}`, { method: "POST" }).then((r) => {
        if (r.erros) return mensagem("Erro:", "erro", r.erros);
        S.inst = r.instancia;
        verificar();
      }).catch(erroGeral);
    } else if (t.dataset.tabDia !== undefined || t.dataset.tabTurno !== undefined) {
      const nome = t.dataset.tabDia ?? t.dataset.tabTurno;
      const linha = t.closest("tr");
      const data = linha.querySelector("[data-tab-dia]").value;
      const turno = Number(linha.querySelector("[data-tab-turno]").value);
      const i = S.marcacoes.findIndex((m) => m.uc === nome);
      if (!data) { if (i >= 0) retirar(nome, null); return; }
      moverPara(nome, i >= 0 ? i : null, data, turno);
    }
  });

  ligarArrastar();
  ligarLargarFicheiro();
}

arrancar();
