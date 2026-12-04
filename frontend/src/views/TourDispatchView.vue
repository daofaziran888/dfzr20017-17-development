<template>
  <section class="page tour-page" data-module="tour_dispatch">
    <header class="page-head">
      <div>
        <h2>巡演签派清册</h2>
        <p class="page-desc">
          导入合作方行程文件后逐行核对文件行号、举办时间与重复场次；合法场次送合作方签派，
          同一巡演场次的原批准行与改期行只能在一个日期办结，未签行保留实际原因与原行号。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="tour-open-import" type="button" @click="openImport">
          导入行程文件
        </button>
        <button class="btn" data-testid="tour-refresh" type="button" @click="reload">刷新清册</button>
        <RouterLink class="btn" to="/cooperation">前往合作交流签订协议</RouterLink>
      </div>
    </header>

    <p v-if="notice" class="notice-bar" role="status" data-testid="tour-notice">{{ notice }}</p>
    <p v-if="errorMessage" class="error-text notice-bar" role="alert" data-testid="tour-error">{{ errorMessage }}</p>

    <div class="stat-row">
      <article v-for="card in statCards" :key="card.label" class="stat-card">
        <span class="stat-label">{{ card.label }}</span>
        <strong class="stat-value">{{ card.value }}</strong>
      </article>
    </div>

    <!-- 同场二选一与搭建决定 -->
    <section class="group-panel" data-testid="tour-groups">
      <h3>同场签派与搭建决定</h3>
      <p v-if="!groups.length" class="muted">暂无场次分组，先导入合作方行程文件。</p>
      <article v-for="group in groups" :key="group.session_key" class="group-card"
               :data-testid="`tour-group-${group.session_key}`" :data-resolution="group.resolution">
        <header class="group-head">
          <div>
            <strong>{{ group.场次编号 }}</strong>
            <span class="muted">{{ group.巡演名称 }}</span>
          </div>
          <span class="decision-badge" :class="`decision-${group.resolution}`" data-testid="tour-setup-decision">
            {{ group.搭建决定 }}
          </span>
        </header>
        <div class="table-scroll">
          <table class="data-table compact">
            <thead>
              <tr>
                <th>文件行号</th><th>举办时间</th><th>场地</th><th>行程类型</th>
                <th>搭建情况</th><th>清册状态</th><th>出处 / 未签原因</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in group.rows" :key="row.id" :data-testid="`tour-group-row-${row.id}`">
                <td>{{ row.文件行号 }}</td>
                <td>{{ row.举办时间 }}</td>
                <td>{{ row.举办场地 || '—' }}</td>
                <td>{{ row.行程类型 || '—' }}</td>
                <td>{{ row.搭建情况 || '—' }}</td>
                <td><span class="status-pill" :data-status="row.status">{{ row.status }}</span></td>
                <td class="reason-cell">
                  <div class="provenance">{{ row.出处 }}</div>
                  <div v-if="row.未签原因" class="unsigned-reason">{{ row.未签原因 }}</div>
                  <div v-else-if="row.搭建指引" class="setup-guide">{{ row.搭建指引 }}</div>
                  <div v-else-if="row.运输安排" class="transport-guide">{{ row.运输安排 }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </section>

    <!-- 清册明细 -->
    <h3 class="section-title">签派清册明细</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>出处（文件:行号）</th><th>场次编号</th><th>巡演名称</th><th>举办时间</th>
            <th>举办场地</th><th>合作方 / 接收方</th><th>行程类型</th><th>搭建情况</th>
            <th>状态</th><th>承接结论 / 指引 / 未签原因</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="String(row.id)" :data-testid="`tour-row-${row.id}`" :data-status="row.status">
            <td>
              <div>{{ row.来源文件 || '—' }}</div>
              <div class="muted">第 {{ row.文件行号 }} 行</div>
            </td>
            <td>{{ row.场次编号 }}</td>
            <td>{{ row.巡演名称 || '—' }}</td>
            <td>
              <span :class="{ 'bad-time': row.时间合法 === false }">{{ row.举办时间 }}</span>
              <div v-if="row.时间合法 === false && row.时间错误" class="bad-reason">{{ row.时间错误 }}</div>
            </td>
            <td>{{ row.举办场地 || '—' }}</td>
            <td>{{ row.接收方 || row.合作方 || '—' }}</td>
            <td>{{ row.行程类型 || '—' }}</td>
            <td>{{ row.搭建情况 || '—' }}</td>
            <td><span class="status-pill" :data-status="row.status">{{ row.status }}</span></td>
            <td class="reason-cell">
              <div v-if="row.承接结论" class="conclusion">{{ row.承接结论 }}</div>
              <div v-if="row.未签原因" class="unsigned-reason">{{ row.未签原因 }}</div>
              <div v-else-if="row.搭建指引" class="setup-guide">{{ row.搭建指引 }}</div>
              <div v-if="row.领用协议编号" class="requisition">已领用：{{ row.领用协议编号 }}</div>
            </td>
            <td class="row-actions tour-actions">
              <template v-if="row.status === '时间待更正'">
                <input
                  v-model="correctDrafts[row.id]"
                  class="correct-input"
                  :data-testid="`tour-correct-input-${row.id}`"
                  placeholder="更正后的时间，如 2026-11-15 14:00"
                />
                <button class="link" type="button" :data-testid="`tour-action-${row.id}-correct`"
                        @click="correctTime(row)">更正时间</button>
              </template>
              <template v-else-if="!isTerminal(row.status)">
                <button class="link" type="button" :data-testid="`tour-action-${row.id}-dispatch`"
                        @click="dispatch(row)">送签</button>
                <button class="link" type="button" :data-testid="`tour-action-${row.id}-original`"
                        @click="resolve(row, 'original')">原地办结</button>
                <button class="link" type="button" :data-testid="`tour-action-${row.id}-rescheduled`"
                        @click="resolve(row, 'rescheduled')">改期办结</button>
              </template>
              <span v-else class="muted">已办结</span>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="11" class="empty-state">暂无巡演签派清册数据，可先导入合作方行程文件</td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条清册行（含示例数据）</span>
      <span>同场活动仅在一个日期签派；未签行保留实际原因与原行号</span>
    </footer>

    <!-- 导入预览弹窗 -->
    <div v-if="showImport" class="modal-backdrop" data-testid="tour-import-modal" @click.self="closeImport">
      <form class="modal tour-import-modal" @submit.prevent="submitCommit">
        <h3>导入合作方行程</h3>
        <label class="create-field">
          <span>行程文件名（用于保留出处）</span>
          <input v-model="importForm.fileName" data-testid="tour-import-file-name"
                 placeholder="例如：华东巡演行程_合作方.csv" />
        </label>
        <label class="create-field">
          <span>选择本地行程文件（CSV / JSON，读取后可预览）</span>
          <input type="file" accept=".csv,.json,.txt,text/csv,application/json"
                 data-testid="tour-import-file" @change="onFileChange" />
        </label>
        <label class="create-field">
          <span>或直接粘贴行程内容（首行可为表头：巡演场次,举办时间,举办场地,合作方,行程类型,搭建情况）</span>
          <textarea v-model="importForm.content" class="import-textarea" rows="7"
                    data-testid="tour-import-content"
                    placeholder="巡演场次,巡演名称,举办时间,举办场地,合作方,行程类型,搭建情况&#10;TOUR-001,非遗巡演,2026-10-18 19:30,苏州文化中心,江南合作方,原批准,搭建已经开始"></textarea>
        </label>
        <div class="range-row">
          <label class="create-field range-field">
            <span>合同范围起（可选）</span>
            <input v-model="importForm.contractStart" data-testid="tour-import-start" placeholder="2026-09-01" />
          </label>
          <label class="create-field range-field">
            <span>合同范围止（可选）</span>
            <input v-model="importForm.contractEnd" data-testid="tour-import-end" placeholder="2026-12-31" />
          </label>
        </div>

        <div class="modal-actions">
          <button class="btn" type="button" data-testid="tour-preview-btn" :disabled="previewing"
                  @click="runPreview">
            {{ previewing ? '预览解析中…' : '生成导入预览' }}
          </button>
          <button class="btn primary" type="submit" data-testid="tour-commit-btn" :disabled="committing">
            {{ committing ? '导入中…' : '确认导入清册' }}
          </button>
          <button class="btn ghost" type="button" @click="closeImport">关闭</button>
        </div>

        <div v-if="preview" class="preview-result" data-testid="tour-preview-result">
          <p class="preview-summary">{{ preview.message }}</p>
          <div class="table-scroll preview-table">
            <table class="data-table compact">
              <thead>
                <tr><th>文件行号</th><th>场次</th><th>举办时间</th><th>时间校验</th>
                  <th>重复场次</th><th>合同范围</th><th>原申请</th></tr>
              </thead>
              <tbody>
                <tr v-for="line in preview.lines" :key="`${line.来源文件}-${line.文件行号}`"
                    :data-testid="`tour-preview-line-${line.文件行号}`">
                  <td>{{ line.文件行号 }}</td>
                  <td>{{ line.场次编号 }}</td>
                  <td :class="{ 'bad-time': line.时间合法 === false }">{{ line.举办时间 }}</td>
                  <td>
                    <span :class="line.时间合法 ? 'ok-badge' : 'bad-badge'">
                      {{ line.时间合法 ? '合法' : '非法·保留行号' }}
                    </span>
                    <div v-if="line.时间错误" class="bad-reason">{{ line.时间错误 }}</div>
                  </td>
                  <td>
                    <span v-if="line.重复场次" class="warn-badge">重复场次</span>
                    <span v-else class="muted">—</span>
                    <div v-if="line.重复场次提示" class="bad-reason">{{ line.重复场次提示 }}</div>
                  </td>
                  <td>
                    <span :class="line.符合合作范围 ? 'ok-badge' : 'bad-badge'">
                      {{ line.符合合作范围 ? '范围内' : '范围外/待校验' }}
                    </span>
                  </td>
                  <td>
                    <span v-if="line.已存在原申请" class="warn-badge">
                      原申请 #{{ line.原申请ID }}（{{ line.原申请状态 }}）
                    </span>
                    <span v-else class="muted">新行</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="muted preview-tip">
            非法时间行入库后保留原文件行号，可在清册明细中「更正时间」；合法行导入后即可送签。
            同一文件、同一场次重复导入会识别原申请，已签派安排保留原时间与接收方。
          </p>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import {
  acceptTourRow,
  commitTourImport,
  correctTourTime,
  dispatchTourRow,
  listSessionGroups,
  previewTourImport,
  type ImportResult,
  type SessionGroup,
  type TourRow,
} from '@/api/tour-dispatch'

const rows = ref<TourRow[]>([])
const total = ref(0)
const groups = ref<SessionGroup[]>([])
const errorMessage = ref('')
const notice = ref('')

const showImport = ref(false)
const previewing = ref(false)
const committing = ref(false)
const preview = ref<ImportResult | null>(null)
const correctDrafts = reactive<Record<number, string>>({})
const importForm = reactive({
  fileName: '',
  content: '',
  contractStart: '',
  contractEnd: '',
})

const TERMINAL = new Set(['原地办结', '改期办结', '未签'])

const statCards = computed(() => [
  { label: '清册场次总数', value: total.value },
  { label: '时间待更正', value: rows.value.filter((r) => r.status === '时间待更正').length },
  { label: '待送签', value: rows.value.filter((r) => r.status === '待送签').length },
  { label: '已送签待承接', value: rows.value.filter((r) => r.status === '已送签').length },
  { label: '原地/改期办结', value: rows.value.filter((r) => r.status === '原地办结' || r.status === '改期办结').length },
  { label: '未签留痕', value: rows.value.filter((r) => r.status === '未签').length },
])

function isTerminal(status: string): boolean {
  return TERMINAL.has(status)
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries('tour_dispatch', {})
    if (current !== requestNumber) return
    rows.value = payload.items as TourRow[]
    total.value = payload.total
    const groupPayload = await listSessionGroups()
    if (current === requestNumber) groups.value = groupPayload.groups
  } catch (error) {
    if (current === requestNumber) {
      errorMessage.value = error instanceof Error ? error.message : '巡演签派清册读取失败'
    }
  }
}

function openImport() {
  errorMessage.value = ''
  notice.value = ''
  preview.value = null
  importForm.fileName = ''
  importForm.content = ''
  importForm.contractStart = ''
  importForm.contractEnd = ''
  showImport.value = true
}

function closeImport() {
  showImport.value = false
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (!importForm.fileName) importForm.fileName = file.name
  const reader = new FileReader()
  reader.onload = () => {
    importForm.content = String(reader.result ?? '')
  }
  reader.onerror = () => {
    errorMessage.value = '行程文件读取失败，请改用粘贴内容'
  }
  reader.readAsText(file)
}

function buildBody() {
  return {
    file_name: importForm.fileName || undefined,
    content: importForm.content || undefined,
    contract_start: importForm.contractStart || undefined,
    contract_end: importForm.contractEnd || undefined,
  }
}

async function runPreview() {
  errorMessage.value = ''
  if (!importForm.content.trim()) {
    errorMessage.value = '请先选择行程文件或粘贴行程内容'
    return
  }
  previewing.value = true
  try {
    preview.value = await previewTourImport(buildBody())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '预览失败'
  } finally {
    previewing.value = false
  }
}

async function submitCommit() {
  errorMessage.value = ''
  if (!importForm.content.trim()) {
    errorMessage.value = '请先选择行程文件或粘贴行程内容'
    return
  }
  committing.value = true
  try {
    const result = await commitTourImport(buildBody())
    notice.value = result.message
    showImport.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导入失败'
  } finally {
    committing.value = false
  }
}

async function dispatch(row: TourRow) {
  errorMessage.value = ''
  try {
    const result = await dispatchTourRow(Number(row.id), row.接收方 || undefined)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '送签失败'
  }
}

async function resolve(row: TourRow, resolution: 'original' | 'rescheduled') {
  errorMessage.value = ''
  try {
    const result = await acceptTourRow(Number(row.id), resolution)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '承接办结失败'
  }
}

async function correctTime(row: TourRow) {
  errorMessage.value = ''
  const value = (correctDrafts[Number(row.id)] || '').trim()
  if (!value) {
    errorMessage.value = '请填写更正后的举办时间'
    return
  }
  try {
    const result = await correctTourTime(Number(row.id), value)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    delete correctDrafts[Number(row.id)]
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '时间更正失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.notice-bar {
  background: #e7f4ec;
  border: 1px solid #b7dcc4;
  color: #1d5c3a;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 13px;
  margin: 10px 0;
  white-space: pre-wrap;
}
.notice-bar.error-text {
  background: #fdeceb;
  border-color: #f3b6b0;
  color: #b42318;
}
.muted { color: var(--muted); font-size: 12px; }
.section-title { margin: 22px 0 10px; font-size: 17px; }
.group-panel { margin-top: 18px; display: flex; flex-direction: column; gap: 12px; }
.group-panel h3 { margin: 0; font-size: 16px; }
.group-card {
  background: #fff;
  border: 1px solid var(--border);
  border-left: 4px solid #708c70;
  border-radius: 10px;
  padding: 12px 14px;
}
.group-card[data-resolution='original'] { border-left-color: #2f7d4f; }
.group-card[data-resolution='rescheduled'] { border-left-color: #b07a1e; }
.group-card[data-resolution='pending'] { border-left-color: #94a3b8; }
.group-head {
  display: flex; justify-content: space-between; align-items: center; gap: 12px;
  flex-wrap: wrap; margin-bottom: 10px;
}
.group-head strong { margin-right: 10px; font-size: 15px; }
.decision-badge {
  font-size: 13px; padding: 6px 12px; border-radius: 999px;
  background: #eef2f0; color: #344e40; border: 1px solid var(--border);
}
.decision-original { background: #e3f3e8; color: #1d5c3a; border-color: #b7dcc4; font-weight: 700; }
.decision-rescheduled { background: #fbf1dd; color: #8a5a12; border-color: #e8cf9a; font-weight: 700; }
.decision-pending { background: #f1f5f9; color: #475569; }
.data-table.compact th, .data-table.compact td { padding: 7px 9px; font-size: 12.5px; }
.status-pill {
  display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 12px;
  background: #eef2f0; color: #344e40; white-space: nowrap;
}
.status-pill[data-status='时间待更正'] { background: #fdeceb; color: #b42318; }
.status-pill[data-status='待送签'] { background: #e8f0fe; color: #1f4fa8; }
.status-pill[data-status='已送签'] { background: #fff4e0; color: #9a6208; }
.status-pill[data-status='原地办结'] { background: #e3f3e8; color: #1d5c3a; font-weight: 700; }
.status-pill[data-status='改期办结'] { background: #fbf1dd; color: #8a5a12; font-weight: 700; }
.status-pill[data-status='未签'] { background: #f1f5f9; color: #64748b; }
.reason-cell { min-width: 220px; max-width: 380px; }
.provenance { font-size: 12px; color: #50665e; }
.unsigned-reason { font-size: 12px; color: #8a3a2f; margin-top: 4px; line-height: 1.5; }
.setup-guide, .transport-guide, .conclusion, .requisition {
  font-size: 12px; margin-top: 4px; line-height: 1.5; color: #1d5c3a;
}
.transport-guide { color: #8a5a12; }
.requisition { color: #1f4fa8; }
.bad-time { color: #b42318; font-weight: 600; }
.bad-reason { color: #b42318; font-size: 11.5px; margin-top: 2px; line-height: 1.4; }
.ok-badge { color: #1d5c3a; background: #e3f3e8; border-radius: 6px; padding: 1px 8px; font-size: 12px; white-space: nowrap; }
.bad-badge { color: #b42318; background: #fdeceb; border-radius: 6px; padding: 1px 8px; font-size: 12px; white-space: nowrap; }
.warn-badge { color: #8a5a12; background: #fbf1dd; border-radius: 6px; padding: 1px 8px; font-size: 12px; white-space: nowrap; }
.tour-actions { min-width: 230px; align-items: flex-start; }
.correct-input {
  width: 100%; min-width: 180px; margin-bottom: 4px;
  border: 1px solid #9eafa4; border-radius: 6px; padding: 6px 8px; font: inherit; font-size: 12.5px;
}
.tour-import-modal { width: min(860px, 100%); }
.import-textarea {
  width: 100%; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px;
  font: 12.5px/1.5 ui-monospace, Menlo, Consolas, monospace; resize: vertical;
}
.range-row { display: flex; gap: 12px; }
.range-field { flex: 1; }
.modal-actions { display: flex; gap: 10px; flex-wrap: wrap; margin: 12px 0; }
.preview-result { margin-top: 14px; border-top: 1px solid var(--border); padding-top: 12px; }
.preview-summary { font-size: 13px; font-weight: 600; margin: 0 0 8px; }
.preview-table { max-height: 320px; }
.preview-tip { margin: 8px 0 0; line-height: 1.6; }
</style>
