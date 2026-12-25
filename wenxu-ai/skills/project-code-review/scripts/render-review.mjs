import fs from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const textIsPresent = (value) => typeof value === 'string' && value.trim().length > 0;
const integerBetween = (value, low, high) => Number.isInteger(value) && value >= low && value <= high;
const scoreStatus = (value) => Array.isArray(value) ? '区间' : (typeof value === 'number' ? '已评分' : value);
const formStatus = (value) => typeof value === 'number' ? (value === 0 ? '已确认未做' : '已评分') : value;

function requireValue(condition, message) {
  if (!condition) throw new Error(message);
}

// 直接读取技能内的规则表，避免对话评分和工作簿分别维护权重、名称。
const references = new URL('../references/', import.meta.url);

function readTable(source, firstColumn) {
  const lines = source.split(/\r?\n/).map(line => line.trim());
  const cells = line => line.slice(1, -1).split('|').map(cell => cell.trim());
  const start = lines.findIndex(line => line.startsWith('|') && cells(line)[0] === firstColumn);
  requireValue(start >= 0 && lines[start + 1]?.startsWith('|'), '找不到规则表 ' + firstColumn);
  const headers = cells(lines[start]);
  const rows = [];
  for (const line of lines.slice(start + 2)) {
    if (!line.startsWith('|')) break;
    const row = cells(line);
    requireValue(line.endsWith('|') && row.length === headers.length, firstColumn + ' 表列数有误');
    rows.push(row);
  }
  return { headers, rows };
}

const model = await fs.readFile(new URL('scoring-model-v1.md', references), 'utf8');
const dimensionSpecs = readTable(model, '维度').rows.filter(([name]) => name !== '合计');
const dimensions = Object.fromEntries(dimensionSpecs.map(([name, id]) => [id, name]));
const criteriaRows = readTable(model, '编号').rows;
const criteria = Object.fromEntries(criteriaRows.map(([id, name]) => [id, name]));
requireValue(model.includes('工程评分模型 V1.2') && dimensionSpecs.length === 6
  && Object.keys(dimensions).join('') === 'ACSTRE' && Object.values(dimensions).every(textIsPresent)
  && criteriaRows.length === 20 && Object.keys(criteria).length === 20
  && dimensionSpecs.every(([, , count]) => integerBetween(Number(count), 1, 9))
  && dimensionSpecs.flatMap(([, id, count]) => Array.from({ length: Number(count) }, (_, i) => id + (i + 1)))
    .join() === Object.keys(criteria).join()
  && Object.values(criteria).every(textIsPresent), '工程评分模型 V1.2 的维度或评分项有误');

const profileTable = readTable(model, 'Profile');
const profiles = Object.fromEntries(profileTable.rows.map(([name, , ...weights]) => [name, weights.map(Number)]));
requireValue(profileTable.headers.slice(2).join() === Object.keys(dimensions).join()
  && profileTable.rows.length === 5 && Object.keys(profiles).length === 5
  && profileTable.rows.every(([name, , ...weights]) => name && weights.every(w => /^\d+$/.test(w))
    && profiles[name].reduce((sum, weight) => sum + weight, 0) === 100),
  '工程评分模型的 Profile 列顺序、名称或权重有误');

const mapping = await fs.readFile(new URL('ai-code-review-checklist.md', references), 'utf8');
const formRows = readTable(mapping, '原表行').rows;
const form = Object.fromEntries(formRows.map(([id, name]) => [id, name]));
requireValue(formRows.length === 20 && Object.keys(form).length === 20
  && formRows.every(([id, name]) => /^\d+$/.test(id) && name)
  && [33, 34, 35, 36].every(id => Object.hasOwn(form, id)), 'AI 辅助版评审表的行号或检查点有误');

async function loadLibrary() {
  const file = new URL('project-scoring-criteria.md', references);
  const source = await fs.readFile(file, 'utf8');
  const rows = readTable(source, '编号').rows;
  const ids = new Set(rows.map(([id]) => id));
  const groups = [...new Set(rows.map(([id]) => id.split('-')[0]))];
  requireValue(source.includes('检查项库 V1.0') && rows.length === 48 && ids.size === rows.length
    && groups.join() === Object.keys(criteria).join()
    && rows.every(([id, name, , standard], index) => {
      const [group, ordinal] = id.split('-');
      return /^[ACSTRE]\d-0[1-5]$/.test(id) && name && standard && (Number(ordinal) === 1
        || rows[index - 1]?.[0] === group + '-0' + (Number(ordinal) - 1));
    }),
    '检查项库不符合 V1.0，请核对本技能 references 中的版本和完整性');
  return rows;
}

const excluded = new Set(['N/A', '范围外', '合并计分']);
const itemStates = { 'N/A':'不适用', 'U':'待补证', '待评测':'待评测', '待确认':'待确认', '范围外':'范围外', '合并计分':'合并计分' };

function prepareItems(scope, library, phase) {
  const items = scope.items;
  requireValue(items && Object.keys(items).length === library.length, scope.name + ' 应保留检查项库的全部 48 项');
  const groups = {};
  const rows = library.map(([id, name, , standard]) => {
    const item = items[id];
    const label = scope.name + ' ' + id;
    requireValue(item && textIsPresent(item.detail), label + ' 缺少项目依据或不适用理由');
    const group = id.split('-')[0];
    const entry = { id, group, name, standard, detail:item.detail, value:item.value, label };
    if (item.value === '合并计分') {
      requireValue(item.mergedInto !== id && Object.hasOwn(items, item.mergedInto)
        && !excluded.has(items[item.mergedInto]?.value), label + ' 需关联另一条实际计分项');
      entry.detail = '并入 ' + item.mergedInto + '。' + item.detail;
    }
    (groups[group] ??= []).push(entry);
    return entry;
  });
  for (const group of Object.keys(criteria)) {
    const check = scope.checks?.[group];
    requireValue(check && groups[group], scope.name + ' 缺少上位项 ' + group);
    const applicable = groups[group].filter(row => !excluded.has(row.value));
    let low = 0, high = 0;
    applicable.forEach((row, index) => {
      const value = row.value;
      const max = Math.floor(5 / applicable.length) + Number(index < 5 % applicable.length);
      row.max = max;
      const range = Array.isArray(value) && value.length === 2 && value.every(v => integerBetween(v, 0, max))
        && value[0] < value[1];
      const unknown = value === 'U' || value === '待确认' || (phase === 'plan' && value === '待评测');
      requireValue(unknown || (phase === 'final' && (range || integerBetween(value, 0, max))),
        row.label + ' 分值或状态无效，满分为 ' + max);
      low += unknown ? 0 : range ? value[0] : value;
      high += unknown ? max : range ? value[1] : value;
    });
    if (phase === 'plan') continue;
    const value = !applicable.length ? 'N/A' : low === high ? low : low === 0 && high === 5 ? 'U' : [low, high];
    requireValue(check.value === undefined || JSON.stringify(check.value) === JSON.stringify(value),
      scope.name + ' ' + group + ' 与子项汇总冲突，预期 ' + JSON.stringify(value));
    check.value = value;
  }
  return rows;
}

function validate(report) {
  requireValue(['plan', 'final'].includes(report.phase), 'phase 需为 plan 或 final');
  requireValue(/^\d{4}-\d{2}-\d{2}$/.test(report.date) && Number.isFinite(Date.parse(report.date))
    && new Date(report.date).toISOString().slice(0, 10) === report.date, 'date 需为有效日期 YYYY-MM-DD');
  requireValue(Array.isArray(report.scopes) && report.scopes.length > 0, '至少提供一个评审范围');
  const scopeNames = new Set();
  const findingIds = new Set();
  for (const scope of report.scopes) {
    requireValue(!Object.hasOwn(scope, 'criteriaRows'), '请用 scopes[].items 提交检查项库明细，避免字段被忽略');
    const label = scope.name;
    requireValue(textIsPresent(label) && !scopeNames.has(label.toLowerCase()) && !/[?*~<>=]/.test(label),
      '评审范围名称须唯一且不含通配符或运算符');
    scopeNames.add(label.toLowerCase());
    requireValue(Object.hasOwn(profiles, scope.profile), label + ' 的 Profile 无效');
    requireValue(textIsPresent(scope.snapshot) && textIsPresent(scope.coverage), label + ' 缺少快照或抽样范围');
    requireValue(Object.keys(scope.checks ?? {}).length === Object.keys(criteria).length, label + ' 应包含 20 项工程要点');
    for (const id of Object.keys(criteria)) {
      const row = scope.checks[id];
      const key = label + ' ' + id;
      requireValue(row && ['target', 'question', 'verify', 'source'].every((field) => textIsPresent(row[field])),
        key + ' 缺少对象、问题、核验方法或来源');
      requireValue(['高', '中', '低'].includes(row.priority), key + ' 优先级无效');
      if (report.phase === 'plan') continue;
      const value = row.value;
      const isRange = Array.isArray(value) && value.length === 2 && value.every((edge) => integerBetween(edge, 0, 5)) && value[0] < value[1];
      requireValue(integerBetween(value, 0, 5) || ['U', 'N/A'].includes(value) || isRange, key + ' 分值或状态无效');
      requireValue(textIsPresent(row.evidence) && textIsPresent(row.detail), key + ' 缺少证据定位或判断');
    }
    if (report.phase === 'plan') continue;
    if (scope.summary !== undefined) {
      requireValue(['strengths', 'priority', 'risks'].every(key => textIsPresent(scope.summary?.[key])),
        label + ' 的 summary 需写明已核实的优点、首要改进及风险与待补证');
    }
    for (const [id, cap] of Object.entries(scope.caps ?? {})) {
      requireValue(Object.hasOwn(dimensions, id) && integerBetween(cap.limit, 0, 100) && textIsPresent(cap.reason), label + ' 维度上限无效');
    }
    if (scope.original) {
      requireValue(Object.keys(scope.original).length === Object.keys(form).length, label + ' 原表需包含全部 20 项');
      for (const id of Object.keys(form)) {
        const row = scope.original[id];
        const value = row?.value;
        requireValue(integerBetween(value, 0, 5) || ['U', 'N/A'].includes(value) || (Number(id) >= 33 && value === '已豁免'),
          label + ' 原表第 ' + id + ' 行得分或状态无效');
        requireValue(textIsPresent(row.evidence) && textIsPresent(row.detail), label + ' 原表第 ' + id + ' 行缺少证据或判断');
      }
    }
    requireValue(Array.isArray(scope.findings) && Array.isArray(scope.evidence), label + ' 缺少 findings 或 evidence 数组');
    for (const finding of scope.findings) {
      requireValue(textIsPresent(finding.id) && !findingIds.has(finding.id), label + ' 发现编号缺失或重复');
      findingIds.add(finding.id);
      requireValue(Object.hasOwn(criteria, finding.item) && ['P0', 'P1', 'P2', 'P3'].includes(finding.severity)
        && ['title', 'where', 'evidence', 'condition', 'impact', 'fix', 'retest'].every((field) => textIsPresent(finding[field])),
        finding.id + ' 缺少主要评分项、证据、影响或复验信息');
    }
    const evidenceIds = new Set();
    for (const row of scope.evidence) {
      requireValue(['验证', '关键待补证', '待补证', '范围说明'].includes(row.kind)
        && ['id', 'subject', 'result', 'source', 'next'].every((field) => textIsPresent(row[field])),
        label + ' 存在不完整的验证或补证记录');
      requireValue(!evidenceIds.has(row.id), label + ' 证据编号重复 ' + row.id);
      evidenceIds.add(row.id);
    }
  }
}

const theme = {
  text: '#202B36', title: '#233B50', muted: '#536679', rule: '#B7C9D4', header: '#E9EFF3',
  stripe: '#F7F9FB', input: '#FFF3DC', red: '#A02932', redFill: '#FCE8E9',
};
const font = 'Helvetica Neue';
const first = 6;

function literal(value) {
  return typeof value === 'string' && /^\s*=/.test(value) ? "'" + value : (value ?? null);
}

function setValues(sheet, range, values) {
  sheet.getRange(range).values = values.map((row) => row.map(literal));
}

function table(wb, name, title, headers, widths, rows, { freeze = true, headerRow = first - 1 } = {}) {
  const sheet = wb.worksheets.add(name);
  const end = String.fromCharCode(65 + headers.length);
  const dataRow = headerRow + 1;
  const last = Math.max(dataRow, headerRow + rows.length);
  sheet.showGridLines = false;
  sheet.getRange('A:A').format.columnWidth = 2.83203125;
  widths.forEach((width, index) => {
    const col = String.fromCharCode(66 + index);
    sheet.getRange(col + ':' + col).format.columnWidthPx = width;
  });
  const block = sheet.getRange('B2:' + end + last);
  block.format.font = { name: font, size: 10, color: theme.text };
  block.format.verticalAlignment = 'center';
  setValues(sheet, 'B2:B3', [[title], [name]]);
  sheet.getRange('B2').format.font = { name: font, size: 14, bold: true, color: theme.title };
  sheet.getRange('B2:' + end + '2').format.borders = { bottom: { style: 'thin', color: theme.rule } };
  sheet.getRange('B2').format.rowHeight = 22;
  sheet.getRange('B3').format.font.color = theme.muted;
  const headerAddress = 'B' + headerRow + ':' + end + headerRow;
  setValues(sheet, headerAddress, [headers]);
  const header = sheet.getRange(headerAddress);
  header.format.fill = theme.header;
  header.format.font.bold = true;
  header.format.horizontalAlignment = 'center';
  header.format.wrapText = true;
  header.format.rowHeight = 25;
  if (rows.length) {
    setValues(sheet, 'B' + dataRow + ':' + end + last, rows.map((row) => headers.map((_, i) => row[i] ?? null)));
    sheet.getRange('B' + dataRow + ':' + end + last).format.wrapText = true;
    rows.forEach((row, index) => {
      const address = 'B' + (dataRow + index) + ':' + end + (dataRow + index);
      const lineCount = Math.max(1, ...row.map((value, col) => String(value ?? '').split('\n')
        .reduce((count, line) => {
          const pixels = [...line].reduce((sum, character) => sum + (character.charCodeAt(0) > 255 ? 14 : 7.2), 0);
          return count + Math.max(1, Math.ceil(pixels / Math.max(24, widths[col] - 15)));
        }, 0)));
      const body = sheet.getRange(address);
      body.format.rowHeight = lineCount === 1 ? 14 : 14 * lineCount + 4;
      if (index % 2 === 1) body.format.fill = theme.stripe;
    });
  }
  if (freeze) sheet.freezePanes.freezeRows(headerRow);
  return sheet;
}

function formula(sheet, cell, expression) {
  sheet.getRange(cell).formulas = [['=' + expression]];
}

function column(name, col, count, start = first) {
  return "'" + name + "'!$" + col + '$' + start + ':$' + col + '$' + (start + Math.max(1, count) - 1);
}

function planRows(scopes) {
  return scopes.flatMap((scope) => Object.entries(criteria).map(([id, label]) => {
    const p = scope.checks[id];
    return [scope.name, id, label, p.target, p.question, p.verify, p.priority, p.source];
  }));
}

function grade(score) {
  return 'IF(' + score + '>=85,"A",IF(' + score + '>=80,"B",IF(' + score + '>=50,"C",IF(' + score + '>=30,"D","E"))))';
}

function conclusionLayout(sheet, start, count, hasOriginal) {
  const end = start + count - 1;
  const baseline = 'D' + start + ':D' + end;
  const tally = (status) => 'COUNTIF(' + baseline + ',"' + status + '")';
  const banner = sheet.getRange('B5:L5');
  banner.merge();
  let text = '"工程基线达标 "&' + tally('达到工程基线') + '&"/"&COUNTA(B' + start + ':B' + end + ')'
    + '&" 个范围，"&' + tally('存在阻断风险') + '&" 个存在阻断风险，"&' + tally('待补证') + '&" 个待补证"'
    + '&IF(' + tally('未达到工程基线') + '>0,"，未达到工程基线 "&' + tally('未达到工程基线') + '&" 个","")'
    + '&IF(' + tally('无适用项') + '>0,"，无适用项 "&' + tally('无适用项') + '&" 个","")';
  if (hasOriginal) text += '&"。原表不合格 "&COUNTIF(E' + start + ':E' + end + ',"不合格")&" 个"';
  formula(sheet, 'B5', text);
  banner.format.fill = theme.title;
  banner.format.font = { name: font, size: 10, bold: true, color: '#FFFFFF' };
  banner.format.verticalAlignment = 'center';
  banner.format.rowHeight = 24;

  const headerRow = start - 1;
  sheet.getRange('G' + headerRow + ':L' + headerRow).merge();
  setValues(sheet, 'B' + headerRow + ':F' + headerRow, [['评审范围', '工程总分（满分 100）', '工程基线', '原表评级', '证据覆盖度']]);
  setValues(sheet, 'G' + headerRow, [['主要判定依据']]);
  const header = sheet.getRange('B' + headerRow + ':L' + headerRow);
  header.format.fill = theme.header;
  header.format.font.bold = true;
  header.format.horizontalAlignment = 'center';
  header.format.rowHeight = 20;
  for (let row = start; row <= end; row += 1) {
    sheet.getRange('G' + row + ':L' + row).merge();
    const band = sheet.getRange('B' + row + ':L' + row);
    band.format.rowHeight = 32;
    if ((row - start) % 2) band.format.fill = theme.stripe;
  }
  const totals = sheet.getRange('C' + start + ':C' + end);
  totals.format.fill = '#DFEAF1';
  totals.format.font = { name: font, size: 10, bold: true, color: theme.title };
  sheet.getRange('C' + start + ':F' + end).format.horizontalAlignment = 'center';
  sheet.getRange('D' + start + ':E' + end).format.font.bold = true;
  sheet.getRange('F' + start + ':F' + end).setNumberFormat('0.0%');
  sheet.getRange('G' + start + ':L' + end).format.wrapText = true;
  sheet.getRange(baseline).conditionalFormats.addCustom('OR($D' + start + '="存在阻断风险",$D' + start + '="未达到工程基线")',
    { fill: theme.redFill, font: { color: theme.red, bold: true } });
  sheet.getRange(baseline).conditionalFormats.addCustom('$D' + start + '="待补证"',
    { fill: theme.input, font: { color: '#705221', bold: true } });
  sheet.getRange('E' + start + ':E' + end).conditionalFormats.addCustom('$E' + start + '="不合格"',
    { fill: theme.redFill, font: { color: theme.red, bold: true } });
}

function noteRows(sheet, start, notes) {
  if (!notes.length) return;
  const end = start + notes.length - 1;
  const block = sheet.getRange('B' + start + ':L' + end);
  block.format.font = { name: font, size: 10, color: theme.text };
  block.format.verticalAlignment = 'center';
  setValues(sheet, 'B' + start + ':C' + end, notes);
  const keys = sheet.getRange('B' + start + ':B' + end);
  keys.format.font.bold = true;
  keys.format.font.color = theme.title;
  keys.format.wrapText = true;
  notes.forEach(([key, text], idx) => {
    const n = start + idx;
    const content = sheet.getRange('C' + n + ':L' + n);
    content.merge();
    content.format.wrapText = true;
    const lines = text.split('\n').reduce((n, line) => n + Math.max(1, Math.ceil([...line].length / 72)), 0);
    content.format.rowHeight = 15 * Math.max(lines, Math.ceil([...key].length / 12)) + 4;
    if (idx % 2 === 1) sheet.getRange('B' + n + ':L' + n).format.fill = theme.stripe;
  });
}

function itemSheet(wb, scopes, phase) {
  const groups = [];
  const rows = [];
  for (const scope of scopes) {
    const byId = {};
    for (const item of scope.itemRows) {
      const { id, group, name, max, value, detail, standard } = item;
      (byId[group] ??= []).push(first + rows.length);
      rows.push([scope.name, id, name, itemStates[value] ?? scoreStatus(value), max ?? null,
        typeof value === 'number' ? value : null, ...(Array.isArray(value) ? value : [null, null]), detail, standard]);
    }
    for (const id of Object.keys(criteria)) groups.push(byId[id]);
  }
  const sheet = table(wb, '检查项库', '工程评分依据 / 检查项库 V1.0',
    ['评审范围', '编号', '检查项', '适用状态', '满分', '得分', '区间下界', '区间上界', '项目依据与适用理由', '满分判据'],
    [155, 76, 193, 86, 56, 56, 76, 76, 330, 275], rows);
  if (phase === 'plan') return groups;
  for (const [idx, row] of rows.entries()) {
    const i = first + idx;
    if (row[4] == null) {
      sheet.getRange('B' + i + ':K' + i).format.font.color = theme.muted;
      continue;
    }
    const missing = row[3] === '待确认' ? '待确认' : '待补证';
    const isRange = row[3] === '区间';
    const input = isRange ? 'H' + i + ':I' + i : 'G' + i;
    sheet.getRange(input).format.fill = theme.input;
    sheet.dataValidations.add({ range:input, rule:{type:'whole', operator:'between', formula1:0, formula2:row[4]} });
    const valid = isRange
      ? 'AND(COUNT(H'+i+':I'+i+')=2,H'+i+'>=0,H'+i+'<I'+i+',I'+i+'<=F'+i+',INT(H'+i+')=H'+i+',INT(I'+i+')=I'+i+')'
      : 'AND(COUNT(G'+i+')=1,G'+i+'>=0,G'+i+'<=F'+i+',INT(G'+i+')=G'+i+')';
    formula(sheet, 'E'+i, 'IF(IFERROR('+valid+',FALSE),"'+(isRange?'区间':'已评分')+'","'+missing+'")');
  }
  sheet.getRange('E6:E'+(first+rows.length-1)).conditionalFormats.addCustom('LEFT($E6,1)="待"',
    {fill:theme.input, font:{bold:true,color:'#895211'}});
  return groups;
}

// 各范围的明细按库顺序相邻排列。缺证行不填零，只有汇总上下界时才计入其可能分值。
function linkItems(detail, i, indexes) {
  const size = indexes.length;
  const col = key => column('检查项库', key, size, indexes[0]);
  const count = state => 'COUNTIF(' + col('E') + ',"' + state + '")';
  const sum = (key, state) => 'SUMIFS(' + col(key) + ',' + col('E') + ',"' + state + '")';
  const known = sum('G', '已评分');
  formula(detail, 'F'+i, 'IF(M'+i+'=0,"N/A",IF('+count('已评分')+'=COUNT('+col('F')+'),"已评分",IF('
    +count('已评分')+'+'+count('区间')+'=0,"U","区间")))');
  formula(detail, 'G'+i, 'IF(OR(F'+i+'="U",F'+i+'="N/A"),"",'+known+'+'+sum('H','区间')+')');
  formula(detail, 'H'+i, 'IF(F'+i+'="区间",'+known+'+'+sum('I','区间')+'+'+sum('F','待补证')+'+'+sum('F','待确认')+',"")');
  formula(detail, 'M'+i, 'SUM('+col('F')+')');
}

function buildWorkbook(Workbook, report) {
  const wb = Workbook.create();
  const scopes = report.scopes;
  const plan = planRows(scopes);
  if (report.phase === 'plan') {
    table(wb, '审查要点', '项目专属审查要点', ['评审范围', '编号', '工程评分项', '检查对象', '检查问题', '核验方法与证据', '优先级', '项目依据'],
      [190, 52, 147, 175, 270, 280, 62, 270], plan);
    table(wb, '验证与补证', '项目快照与抽样范围', ['评审范围', 'Profile', '快照', '抽样范围', '排除和限制'],
      [190, 125, 380, 380, 300], scopes.map((s) => [s.name, s.profile, s.snapshot, s.coverage, s.exclusions]));
    if (scopes[0].itemRows) itemSheet(wb, scopes, report.phase);
    return wb;
  }

  const conclusionStart = 8;
  const highlights = scopes.flatMap(s => {
    if (!s.summary) return [];
    const label = scopes.length === 1 ? '' : s.name + ' · ';
    return [[label + '做得好', s.summary.strengths], [label + '待优化', s.summary.priority],
      [label + '风险与待补证', s.summary.risks]];
  });
  const scoreHeader = conclusionStart + scopes.length + 2 + (highlights.length ? highlights.length + 1 : 0);
  const scoreStart = scoreHeader + 1;
  const summary = table(wb, '审查结论', '软件工程审查 ' + report.date,
    ['评审范围', '工程基线', '总分下界', '总分上界', '证据覆盖度', '成熟度', '原表已评折算', '原表评级', '原表红线', '确认阻断', 'Profile'],
    [208, 165, 135, 108, 105, 75, 111, 106, 110, 96, 128],
    scopes.map((s) => [s.name, null, null, null, null, null, null, null, null, null, s.profile]),
    { freeze: false, headerRow: scoreHeader });
  conclusionLayout(summary, conclusionStart, scopes.length, scopes.some((scope) => scope.original));
  noteRows(summary, conclusionStart + scopes.length + 1, highlights);
  table(wb, '审查要点', '项目专属审查要点', ['评审范围', '编号', '工程评分项', '检查对象', '检查问题', '核验方法与证据', '优先级', '项目依据'],
    [190, 52, 147, 175, 270, 280, 62, 270], plan);

  const dimensionRows = [];
  const detailRows = [];
  const originalRows = [];
  const findingsRows = [];
  const evidenceRows = [];
  for (const scope of scopes) {
    const s = scope.name;
    Object.entries(dimensions).forEach(([id, label], i) => {
      const cap = scope.caps?.[id];
      dimensionRows.push([s, id, label, profiles[scope.profile][i], null, null, null, null, cap?.limit,
        null, null, null, null, cap?.reason]);
    });
    for (const [id, name] of Object.entries(criteria)) {
      const r = scope.checks[id];
      const v = r.value;
      const [low, high] = Array.isArray(v) ? v : [typeof v === 'number' ? v : null, null];
      detailRows.push([s, id, id[0], name, scoreStatus(v), low, high, r.evidence, r.detail]);
    }
    for (const [id, result] of Object.entries(scope.original ?? {})) {
      originalRows.push([s, Number(id), form[id], Number(id) >= 33 ? '是' : '否',
        formStatus(result.value), typeof result.value === 'number' ? result.value : null, null, result.evidence, result.detail]);
    }
    for (const f of scope.findings) {
      findingsRows.push([s, f.id, f.severity, f.item, f.title, f.where, f.evidence, f.condition, f.impact,
        f.fix, f.retest, f.owner ?? null, f.status ?? '待整改']);
    }
    evidenceRows.push([s, '范围与快照', '快照', scope.coverage, '风险分层抽样', scope.snapshot, scope.exclusions ?? null]);
    for (const e of scope.evidence) evidenceRows.push([s, e.kind, e.id, e.subject, e.result, e.source, e.next]);
  }
  const dims = table(wb, '维度评分', '工程维度评分与上限',
    ['评审范围', '维度', '工程维度', '权重', '适用满分', '原始下界', '原始上界', '充分证据满分', '确认上限', '维度下界', '维度上界', '证据覆盖度', '适用权重', '上限依据'],
    [185, 56, 139, 65, 80, 80, 80, 105, 77, 80, 80, 97, 85, 285], dimensionRows);
  const detail = table(wb, '工程明细', '工程评分明细',
    ['评审范围', '编号', '维度', '检查项', '状态', '得分/下界', '区间上界', '证据定位', '判断与补证', '下界计入', '上界计入', '适用满分', '充分证据'],
    [185, 50, 52, 165, 72, 90, 82, 305, 330, 80, 80, 80, 86], detailRows);
  const orig = originalRows.length ? table(wb, '原表评分', 'AI辅助版评审表评分',
    ['评审范围', '原表行', '原表检查项', '红线项', '评分状态', '得分', '红线判定', '证据定位', '判断与补证'],
    [190, 63, 245, 70, 100, 75, 96, 285, 345], originalRows) : null;
  findingsRows.sort((left, right) => left[2].localeCompare(right[2]));
  const findings = table(wb, '问题整改', '已确认问题与整改复验',
    ['评审范围', '问题编号', '严重度', '主要评分项', '问题', '定位', '证据', '触发条件', '影响', '整改方式', '复验标准', '责任人', '整改状态'],
    [165, 80, 64, 85, 185, 215, 240, 190, 210, 225, 225, 95, 90],
    findingsRows.length ? findingsRows : [['本次范围', null, null, null, '未发现可确认的问题']]);
  table(wb, '验证与补证', '快照、验证与证据缺口',
    ['评审范围', '记录类型', '证据编号', '核验内容或覆盖范围', '结果', '命令、路径或快照', '未覆盖范围或最短补证'],
    [178, 105, 82, 252, 140, 420, 292], evidenceRows);

  const itemGroups = scopes[0].itemRows && itemSheet(wb, scopes, report.phase);
  for (let i = first; i < first + detailRows.length; i += 1) {
    if (itemGroups) linkItems(detail, i, itemGroups[i-first]);
    formula(detail, 'K' + i, 'IF(OR(F' + i + '="U",F' + i + '="N/A"),0,G' + i + ')');
    formula(detail, 'L' + i, 'IF(F' + i + '="N/A",0,IF(OR(F' + i + '="U",COUNT(G' + i + ')=0,AND(F' + i
      + '="区间",COUNT(H' + i + ')=0)),5,IF(F' + i + '="区间",H' + i + ',K' + i + ')))');
    if (!itemGroups) formula(detail, 'M' + i, 'IF(F' + i + '="N/A",0,5)');
    formula(detail, 'N' + i, 'IF(AND(F' + i + '="已评分",COUNT(G' + i + ')=1),M' + i + ',0)');
  }
  if (!itemGroups) {
    detail.getRange('G6:H' + (first + detailRows.length - 1)).format.fill = theme.input;
    detail.getRange('F6:F' + (first + detailRows.length - 1)).dataValidation = {
      rule: { type: 'list', values: ['已评分', '区间', 'U', 'N/A'] },
    };
    detail.dataValidations.add({
      range: 'G6:H' + (first + detailRows.length - 1),
      rule: { type: 'whole', operator: 'between', formula1: 0, formula2: 5 },
    });
  }
  for (let i = first; i < first + dimensionRows.length; i += 1) {
    for (const [dest, source] of Object.entries({ F: 'M', G: 'K', H: 'L', I: 'N' })) {
      const ref = (c) => column('工程明细', c, detailRows.length);
      formula(dims, dest + i, 'SUMIFS(' + [ref(source), ref('B'), 'B' + i, ref('D'), 'C' + i].join(',') + ')');
    }
    for (const [dest, source] of [['K', 'G'], ['L', 'H']]) {
      formula(dims, dest + i, 'IF(F' + i + '=0,"",MIN(100*' + source + i + '/F' + i + ',IF(COUNT(J' + i + ')=0,100,J' + i + ')))');
    }
    formula(dims, 'M' + i, 'IFERROR(I' + i + '/F' + i + ',"n.a.")');
    formula(dims, 'N' + i, 'IF(F' + i + '=0,0,E' + i + ')');
  }
  dims.getRange('K6:L' + (first + dimensionRows.length - 1)).setNumberFormat('0.0');
  dims.getRange('M6:M' + (first + dimensionRows.length - 1)).setNumberFormat('0.0%');
  if (orig) {
    for (let i = first; i < first + originalRows.length; i += 1) {
      const status = 'F' + i;
      formula(orig, 'H' + i, 'IF(E' + i + '="否","",IF(' + status + '="已豁免","已豁免",IF(' + status
        + '="已确认未做","触发",IF(AND(' + status + '="已评分",COUNT(G' + i + ')=1,G' + i + '>=1,G' + i
        + '<=5),IF(G' + i + '<=2,"触发","通过"),"待补证"))))');
    }
    const end = first + originalRows.length - 1;
    orig.getRange('F6:G' + end).format.fill = theme.input;
    orig.getRange('F6:F' + end).dataValidation = {
      rule: { type: 'list', values: ['已评分', '已确认未做', 'U', 'N/A', '已豁免'] },
    };
    orig.dataValidations.add({ range: 'G6:G' + end, rule: { type: 'whole', operator: 'between', formula1: 0, formula2: 5 } });
    orig.getRange('H6:H' + end).conditionalFormats.addCustom('$H6="触发"', { fill: theme.redFill, font: { color: theme.red } });
  }
  if (findingsRows.length) {
    findings.getRange('D6:D' + (first + findingsRows.length - 1)).conditionalFormats.addCustom('OR($D6="P0",$D6="P1")',
      { fill: theme.redFill, font: { color: theme.red, bold: true } });
  }

  const scoringLabel = 'B' + (scoreHeader - 1);
  setValues(summary, scoringLabel, [['评分复算']]);
  summary.getRange(scoringLabel).format.font.bold = true;
  const statsHeader = scoreStart + scopes.length + 2;
  const statsEnd = statsHeader + scopes.length;
  setValues(summary, 'B' + statsHeader + ':L' + statsHeader, [[
    '评审范围', '均分下界', '均分上界', 'P0', 'P1', 'P2', 'P3', '原表计分项', '原表分母', '原表待补项', '关键证据缺口',
  ]]);
  const stats = summary.getRange('B' + statsHeader + ':L' + statsEnd);
  stats.format.font = { name: font, size: 10, color: theme.text };
  stats.format.verticalAlignment = 'center';
  stats.format.rowHeight = 14;
  const statsBand = summary.getRange('B' + statsHeader + ':L' + statsHeader);
  statsBand.format.fill = theme.header;
  statsBand.format.font.bold = true;
  statsBand.format.horizontalAlignment = 'center';

  scopes.forEach((scope, index) => {
    const i = scoreStart + index;
    const j = statsHeader + 1 + index;
    const start = first + index * 6;
    const dim = (col) => column('维度评分', col, 6, start);
    const weight = dim('N');
    const wTotal = 'SUM(' + weight + ')';
    const range = (name, col, rows) => column(name, col, rows.length);
    const count = (name, rows, col, rule) => 'COUNTIFS(' + range(name, 'B', rows) + ',B' + i + ',' + range(name, col, rows) + ',' + rule + ')';
    for (const [dest, from] of Object.entries({ D: 'K', E: 'L' })) {
      formula(summary, dest + i, 'IF(' + wTotal + '=0,"",SUMPRODUCT(' + weight + ',' + dim(from) + ')/' + wTotal + ')');
    }
    formula(summary, 'F' + i, 'IFERROR(SUMPRODUCT(' + weight + ',' + dim('M') + ')/' + wTotal + ',"n.a.")');
    const belowCore = (col) => 'OR(' + [start + 1, start + 2].map((r) => 'AND(\'维度评分\'!F' + r
      + '>0,\'维度评分\'!' + col + r + '<60)').join(',') + ')';
    formula(summary, 'C' + i, 'IF(K' + i + '>0,"存在阻断风险",IF(' + wTotal + '=0,"无适用项",IF('
      + belowCore('L') + ',"未达到工程基线",IF(OR(L' + j + '>0,' + belowCore('K') + ',F' + i + '<0.7,'
      + grade('D' + i) + '<>' + grade('E' + i) + '),"待补证",IF(D' + i + '>=80,"达到工程基线","未达到工程基线")))))');
    formula(summary, 'G' + i, 'IF(D' + i + '="","",IF(' + grade('D' + i) + '=' + grade('E' + i) + ','
      + grade('D' + i) + ',' + grade('D' + i) + '&"–"&' + grade('E' + i) + '))');
    formula(summary, 'K' + i, 'SUM(E' + j + ':F' + j + ')');
    formula(summary, 'B' + j, 'B' + i);
    formula(summary, 'C' + j, 'IF(D' + i + '="","",D' + i + '/20)');
    formula(summary, 'D' + j, 'IF(E' + i + '="","",E' + i + '/20)');
    for (const [k, c] of ['E', 'F', 'G', 'H'].entries()) {
      formula(summary, c + j, count('问题整改', findingsRows, 'D', '"P' + k + '"'));
    }
    formula(summary, 'L' + j, count('验证与补证', evidenceRows, 'C', '"关键待补证"'));
    if (scope.original) {
      const origRange = (col) => range('原表评分', col, originalRows);
      const origCount = (col, v) => count('原表评分', originalRows, col, '"' + v + '"');
      const matchScope = origRange('B') + ',B' + i;
      const validScores = [matchScope, origRange('F'), '"已评分"', origRange('G'), '">=1"', origRange('G'), '"<=5"'].join(',');
      formula(summary, 'I' + j, 'COUNTIFS(' + validScores + ')');
      formula(summary, 'J' + j, '5*I' + j);
      formula(summary, 'K' + j, 'COUNTIF(' + matchScope + ')-I' + j + '-' + origCount('F', '已确认未做') + '-'
        + origCount('H', '已豁免') + '-COUNTIFS(' + matchScope + ',' + origRange('F') + ',"N/A",' + origRange('E') + ',"否")');
      formula(summary, 'H' + i, 'IF(J' + j + '=0,"",100*SUMIFS(' + origRange('G') + ',' + validScores + ')/J' + j + ')');
      formula(summary, 'J' + i, 'IF(' + origCount('H', '触发') + '>0,"触发",IF(' + origCount('H', '待补证') + '>0,"待补证","通过或豁免"))');
      const score = 'H' + i;
      formula(summary, 'I' + i, 'IF(J' + i + '="触发","不合格",IF(K' + j + '>0,"待补证",IF(J' + j + '=0,"无可计分项",IF('
        + score + '>=85,"优秀",IF(' + score + '>=70,"合格",IF(' + score + '>=60,"有条件通过","不合格"))))))');
    } else {
      setValues(summary, 'I' + i + ':J' + i, [['未采用', '未采用']]);
    }

    const row = conclusionStart + index;
    for (const [dest, source] of Object.entries({ B: 'B', D: 'C', E: 'I', F: 'F' })) {
      formula(summary, dest + row, source + i);
    }
    const low = 'D' + i;
    const high = 'E' + i;
    formula(summary, 'C' + row, 'IF(' + low + '="","—",TEXT(' + low + ',"0.0")&IF(' + low + '=' + high
      + ',"","–"&TEXT(' + high + ',"0.0")))');

    const blocker = findingsRows.findIndex(([name, , severity]) => name === scope.name && (severity === 'P0' || severity === 'P1'));
    const issueRow = first + blocker;
    const issue = (col) => "'问题整改'!" + col + issueRow;
    const issueNote = blocker < 0 ? '"P0/P1 阻断，详见「问题整改」。"'
      : issue('D') + '&" "&' + issue('C') + '&"，"&' + issue('F');
    const missing = evidenceRows.flatMap(([name, kind], n) => name === scope.name && kind === '关键待补证'
      ? ["'验证与补证'!E" + (first + n)] : []).slice(0, 2);
    const missingNote = missing.length ? '"仍需验证"&' + missing.join('&"、"&') + '&"。"' : '"关键证据待补，详见「验证与补证」。"';
    const pendingNote = 'IF(L' + j + '>0,' + missingNote + ',IF(' + belowCore('K')
      + ',"功能或安全维度区间跨过 60 分门槛。",IF(F' + i
      + '<0.7,"证据覆盖度低于 70%。","总分区间跨越成熟度等级。")))';
    const notMet = 'IF(' + belowCore('L') + ',"功能或安全维度上界低于 60 分。","工程总分下界低于 80 分。")';
    let reason = 'IF(D' + row + '="待补证",' + pendingNote + ',IF(D' + row + '="未达到工程基线",' + notMet
      + ',IF(D' + row + '="达到工程基线","总分下界达到 80 分，关键门槛已满足。","无适用评分项。")))';
    if (scope.original) {
      const startRed = originalRows.findIndex(([name, , , red]) => name === scope.name && red === '是') + first;
      const redRange = (col) => column('原表评分', col, 4, startRed);
      const match = 'MATCH("触发",' + redRange('H') + ',0)';
      const redScore = 'IF(INDEX(' + redRange('F') + ',' + match + ')="已确认未做",0,INDEX(' + redRange('G') + ',' + match + '))';
      reason = 'IF(J' + i + '="触发","原表第 "&INDEX(' + redRange('C') + ',' + match + ')&" 行得 "&' + redScore
        + '&" 分，触发红线。"&CHAR(10)&INDEX(' + redRange('J') + ',' + match + '),' + reason + ')';
    }
    formula(summary, 'G' + row, 'IF(D' + row + '="存在阻断风险",' + issueNote + ',' + reason + ')');
  });
  const endSummary = scoreStart + scopes.length - 1;
  summary.getRange('D' + scoreStart + ':E' + endSummary).setNumberFormat('0.0');
  summary.getRange('F' + scoreStart + ':F' + endSummary).setNumberFormat('0.0%');
  summary.getRange('H' + scoreStart + ':H' + endSummary).setNumberFormat('0.0');
  for (const col of ['C', 'G', 'I', 'J', 'K', 'L']) summary.getRange(col + scoreStart + ':' + col + endSummary).format.horizontalAlignment = 'center';
  summary.getRange('C' + (statsHeader + 1) + ':D' + statsEnd).setNumberFormat('0.00');
  const notes = [
    ['工程口径', '工程评分模型 V1.2。按 Profile 加权，功能与安全维度门槛 60，总分基线 80，证据覆盖度门槛 70%。P0/P1 独立阻断。'],
    ['证据状态', '工程评分的 U 保留 0–5 分区间，N/A 移出分母。覆盖度按证据充分的确定分数计算。'],
  ];
  if (orig) notes.push(
    ['原表口径', '《软件代码审查表》「AI辅助版评审表」B7、A9、B33:B36。折算只计 1–5 分项。'],
    ['原表评级', '优秀 ≥85，合格 ≥70，有条件通过 ≥60。红线 ≤2 直接不合格。尚有待核项时保留待补证状态。'],
  );
  notes.push(['检查明细', itemGroups
    ? '检查项库 V1.0。每个范围保留 48 行，按适用项分配分值后汇总至 20 个上位项。'
    : '旧版汇总数据，只有 20 个上位项，未提供检查项库明细。']);
  notes.push(['审查来源', '项目快照、已执行命令和范围限制见「验证与补证」。']);
  noteRows(summary, statsEnd + 3, notes);
  return wb;
}

async function main() {
  const [dataPath, outPath, dependencyDir, previewDir] = process.argv.slice(2);
  requireValue(dataPath && outPath?.toLowerCase().endsWith('.xlsx') && dependencyDir,
    '用法：node render-review.mjs 审查数据.json 审查报告.xlsx 工作区node_modules [预览目录]');
  await fs.access(outPath).then(
    () => { throw new Error('输出文件已存在，请选用新路径 ' + outPath); },
    (error) => { if (error.code !== 'ENOENT') throw error; },
  );
  const report = JSON.parse((await fs.readFile(dataPath, 'utf8')).replace(/^\uFEFF/, ''));
  requireValue(Array.isArray(report?.scopes) && report.scopes.every(scope => scope
    && typeof scope === 'object' && !Object.hasOwn(scope, 'itemRows')), '请用 scopes[].items 提交检查明细，itemRows 为内部字段');
  if (Array.isArray(report.scopes) && report.scopes.some(scope => scope?.items !== undefined)) {
    const library = await loadLibrary();
    for (const scope of report.scopes) scope.itemRows = prepareItems(scope, library, report.phase);
  } else {
    console.warn('旧版汇总输入：仅生成 20 个上位项，未提供 48 条检查明细。');
  }
  validate(report);
  const resolvePackage = createRequire(path.join(path.resolve(dependencyDir), '.review-renderer.cjs'));
  const { Workbook, SpreadsheetFile } = await import(pathToFileURL(resolvePackage.resolve('@oai/artifact-tool')).href);
  const workbook = buildWorkbook(Workbook, report);
  workbook.recalculate();
  if (previewDir) {
    await fs.mkdir(previewDir, { recursive: true });
    for (const sheet of workbook.worksheets.items) {
      const range = sheet.name === '审查结论' ? undefined : sheet.getUsedRange().address;
      const area = range?.match(/!?([A-Z]+\d+):([A-Z]+)\d+$/);
      const preview = await workbook.render({
        sheetName: sheet.name, ...(area ? { range: area[1] + ':' + area[2] + '12' } : { autoCrop: 'all' }),
        format: 'png', scale: 1,
      });
      await fs.writeFile(path.join(previewDir, sheet.name + '.png'), new Uint8Array(await preview.arrayBuffer()));
    }
  }
  await fs.mkdir(path.dirname(path.resolve(outPath)), { recursive: true });
  await (await SpreadsheetFile.exportXlsx(workbook)).save(outPath);
  console.log('审查工作簿已生成 ' + outPath);
}

main().catch((error) => {
  console.error(error.stack ?? error);
  process.exitCode = 1;
});
