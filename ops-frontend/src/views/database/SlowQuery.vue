<template>
  <div class="page-shell slow-query-page">
    <div class="page-heading slow-query-heading">
      <div>
        <h2>慢 SQL 治理</h2>
        <p>MYSQL慢查询，明细保留 {{ overview.retention_days || 30 }} 天，治理记录长期保留</p>
      </div>
      <div class="heading-actions">
        <div class="freshness">
          <span>{{ syncStatusText }}</span>
          <span v-if="overview.latest_sync && overview.latest_sync.error_message" class="sync-error">{{ overview.latest_sync.error_message }}</span>
        </div>
        <el-button icon="el-icon-document" @click="openSyncRuns">同步记录</el-button>
        <el-button v-if="isAdmin" icon="el-icon-connection" :loading="refreshingProjectGroups" :disabled="refreshingProjectGroups" @click="refreshProjectGroups">刷新归属</el-button>
        <el-button
          v-if="isAdmin"
          icon="el-icon-refresh"
          :loading="syncing"
          :disabled="syncing"
          @click="openSyncDialog"
        >立即同步</el-button>
      </div>
    </div>

    <el-tabs v-model="activeView" class="view-tabs" @tab-click="changeView">
      <el-tab-pane label="问题看板" name="issues" />
      <el-tab-pane label="治理成效" name="governance" />
    </el-tabs>

    <div class="summary-strip">
      <component
        :is="item.action ? 'button' : 'div'"
        v-for="item in summaries"
        :key="item.label"
        :type="item.action ? 'button' : null"
        :class="['summary-item', { 'summary-action': item.action }]"
        @click="applySummaryAction(item.action)"
      >
        <span>{{ item.label }}</span>
        <strong :class="item.tone">{{ item.value }}</strong>
        <small>{{ item.note }}</small>
      </component>
    </div>

    <div class="page-toolbar filter-toolbar" :class="{ 'governance-toolbar': activeView === 'governance' }">
      <el-radio-group v-if="activeView === 'issues'" v-model="query.days" size="small" @change="changeIssuePeriod">
        <el-radio-button :label="1">近1天</el-radio-button>
        <el-radio-button :label="7">近 7 天</el-radio-button>
        <el-radio-button :label="30">近 30 天</el-radio-button>
      </el-radio-group>
      <el-radio-group v-else v-model="governancePeriod" size="small" @change="resetGovernancePage">
        <el-radio-button label="quarter">本季度</el-radio-button>
        <el-radio-button label="year">本年度</el-radio-button>
      </el-radio-group>
      <el-select v-model="query.database_name" clearable filterable placeholder="全部数据库" size="small" @change="search">
        <el-option label="全部数据库" value="" />
        <el-option v-for="item in filterOptions.databases" :key="item" :label="item" :value="item" />
      </el-select>
      <el-select v-if="activeView === 'issues'" v-model="query.project_group" clearable filterable placeholder="全部项目组" size="small" @change="search">
        <el-option label="全部项目组" value="" />
        <el-option v-for="item in filterOptions.project_groups" :key="item" :label="item" :value="item" />
      </el-select>
      <el-select v-if="activeView === 'governance'" v-model="governanceProjectGroup" clearable filterable placeholder="全部项目组" size="small" @change="resetGovernancePage">
        <el-option label="全部项目组" value="" />
        <el-option v-for="item in filterOptions.project_groups" :key="item" :label="item" :value="item" />
      </el-select>
      <el-select v-if="activeView === 'issues'" v-model="query.status" clearable placeholder="全部治理状态" size="small" @change="search">
        <el-option label="全部治理状态" value="" />
        <el-option label="待认领" value="pending" />
        <el-option label="治理中" value="processing" />
        <el-option label="已解决" value="resolved" />
        <el-option label="已忽略" value="ignored" />
      </el-select>
      <el-select v-else v-model="governanceOwner" clearable filterable placeholder="全部负责人" size="small" @change="resetGovernancePage">
        <el-option label="全部负责人" value="" />
        <el-option v-for="item in filterOptions.owners" :key="item" :label="item" :value="item" />
      </el-select>
      <el-input v-model.trim="query.keyword" clearable :placeholder="activeView === 'governance' ? '搜索 SQL、数据库或项目组' : '搜索 SQL、数据库、项目组或负责人'" size="small" @clear="search" @keyup.enter.native="search" />
      <div class="filter-actions">
        <el-button v-if="activeView === 'governance'" icon="el-icon-user" size="small" :disabled="!currentOwner" @click="showMine">只看我的</el-button>
        <el-button type="primary" icon="el-icon-search" size="small" @click="search">查询</el-button>
        <el-button icon="el-icon-refresh-left" size="small" @click="resetFilters">重置</el-button>
      </div>
    </div>

    <div v-show="activeView === 'issues'">
      <section class="analysis-band">
        <div class="section-heading">
          <div><h3>每日趋势</h3><span>按慢查询实际发生时间统计，不使用同步时间代替</span></div>
          <el-radio-group v-model="trendMetric" size="small" @change="renderTrend">
            <el-radio-button label="event_count">出现次数</el-radio-button>
            <el-radio-button label="total_query_time">累计耗时</el-radio-button>
            <el-radio-button label="killed_count">被 Kill</el-radio-button>
          </el-radio-group>
        </div>
        <div ref="trendChart" v-loading="loading" class="trend-chart" />
      </section>

      <section ref="rankingSection" class="ranking-section">
        <div class="section-heading ranking-heading">
          <div>
            <h3>SQL 排行</h3>
            <span>同一实例、数据库下仅参数不同的 SQL 归为同一类</span>
            <el-tag v-if="query.active_days_min" class="recurring-filter" size="mini" type="danger" closable @close="clearRecurringFilter">多日出现：至少 {{ query.active_days_min }} 天</el-tag>
          </div>
          <div class="export-actions">
            <el-button icon="el-icon-document" size="small" @click="openExportRuns">导出记录</el-button>
            <el-button icon="el-icon-download" size="small" :loading="exporting" :disabled="!total" @click="exportRanking">导出 CSV</el-button>
          </div>
        </div>

        <el-table ref="rankingTable" v-loading="loading" :data="items" class="data-table desktop-table" empty-text="暂无慢 SQL 数据" :default-sort="{ prop: 'total_query_time', order: 'descending' }" @sort-change="changeRankingSort">
          <el-table-column type="index" label="#" width="55" :index="tableIndex" />
          <el-table-column label="SQL 模板" min-width="330">
            <template slot-scope="{ row }">
              <button class="sql-link" type="button" @click="openDetail(row)">{{ row.normalized_sql }}</button>
              <div class="sql-meta">{{ row.operation_type }} · {{ row.fingerprint.slice(0, 12) }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="database_name" label="数据库" width="130" />
          <el-table-column label="项目组" width="130" show-overflow-tooltip><template slot-scope="{ row }"><div>{{ row.project_group || '未分配' }}</div><small>{{ row.owner || '未分配负责人' }}</small></template></el-table-column>
          <el-table-column prop="event_count" label="次数" width="85" sortable="custom" />
          <el-table-column prop="total_query_time" label="累计 / 平均耗时" width="145" sortable="custom">
            <template slot-scope="{ row }"><div>{{ formatDuration(row.total_query_time) }}</div><small>{{ formatSeconds(row.avg_query_time) }}/次</small></template>
          </el-table-column>
          <el-table-column prop="max_query_time" label="最大耗时" width="100" sortable="custom"><template slot-scope="{ row }">{{ formatSeconds(row.max_query_time) }}</template></el-table-column>
          <el-table-column prop="max_rows_examined" label="最大扫描行" width="120" sortable="custom"><template slot-scope="{ row }">{{ formatNumber(row.max_rows_examined) }}</template></el-table-column>
          <el-table-column prop="active_days" label="活跃天" width="100" sortable="custom" />
          <el-table-column prop="killed_count" label="Kill" width="75" sortable="custom"><template slot-scope="{ row }"><span :class="{ danger: row.killed_count }">{{ row.killed_count }}</span></template></el-table-column>
          <el-table-column label="治理" width="105"><template slot-scope="{ row }"><el-tag size="mini" :type="statusType(row.governance_status)">{{ statusLabel(row.governance_status) }}</el-tag></template></el-table-column>
          <el-table-column prop="last_seen_at" label="最近出现" width="165" />
        </el-table>

        <div v-loading="loading" class="mobile-list">
          <div v-for="(row, index) in items" :key="row.id" class="sql-card" @click="openDetail(row)">
            <div class="sql-card-head"><span>#{{ tableIndex(index) }}</span><el-tag size="mini" :type="statusType(row.governance_status)">{{ statusLabel(row.governance_status) }}</el-tag></div>
            <div class="mobile-sql">{{ row.normalized_sql }}</div>
            <div class="sql-meta">数据库：{{ row.database_name || '-' }} · 项目组：{{ row.project_group || '未分配' }}</div>
            <div class="mobile-metrics">
              <span><small>次数</small>{{ row.event_count }}</span>
              <span><small>累计耗时</small>{{ formatDuration(row.total_query_time) }}</span>
              <span><small>最慢</small>{{ formatSeconds(row.max_query_time) }}</span>
              <span><small>最大扫描行</small>{{ formatNumber(row.max_rows_examined) }}</span>
            </div>
          </div>
          <div v-if="!loading && !items.length" class="empty-mobile">暂无慢 SQL 数据</div>
        </div>
        <pagination v-show="total" :total="total" :page.sync="query.page" :limit.sync="query.limit" @pagination="loadList" />
      </section>
    </div>

    <div v-if="activeView === 'governance'" class="governance-view">
      <section class="governance-section">
        <div class="section-heading">
          <div><h3>当前{{ distributionDimension === 'group' ? '项目组' : '负责人' }}处理分布</h3><span>统计近 30 天仍活跃的慢 SQL，用于识别团队负载、待认领和积压</span></div>
          <div class="distribution-actions">
            <el-button v-if="isAdmin" icon="el-icon-message" size="small" @click="openWeeklyReportConfig">周报设置</el-button>
            <el-radio-group v-model="distributionDimension" size="small">
              <el-radio-button label="group">按项目组</el-radio-button>
              <el-radio-button label="owner">按负责人</el-radio-button>
            </el-radio-group>
          </div>
        </div>
        <div v-loading="loading" class="distribution-list desktop-table">
          <div v-for="row in distributionRows" :key="distributionDimension === 'group' ? row.project_group : row.owner" class="distribution-row">
            <div class="distribution-name">
              <strong>{{ distributionDimension === 'group' ? row.project_group : row.owner }}</strong>
              <button v-if="canDrillDownGroup(row)" class="distribution-drilldown" type="button" @click="openGroupDetails(row)">
                涉及 {{ row.total }} 类 SQL · 查看明细
              </button>
              <span v-else>涉及 {{ row.total }} 类 SQL</span>
            </div>
            <div class="distribution-metric"><span>待认领</span><button v-if="canDrillDownGroup(row, 'pending')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'pending')">{{ row.pending }}</button><strong v-else>{{ row.pending }}</strong></div>
            <div class="distribution-metric"><span>治理中</span><button v-if="canDrillDownGroup(row, 'processing')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'processing')">{{ row.processing }}</button><strong v-else>{{ row.processing }}</strong></div>
            <div class="distribution-metric"><span>已解决</span><button v-if="canDrillDownGroup(row, 'resolved')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'resolved')">{{ row.resolved }}</button><strong v-else>{{ row.resolved }}</strong></div>
            <div class="distribution-metric"><span>已忽略</span><button v-if="canDrillDownGroup(row, 'ignored')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'ignored')">{{ row.ignored }}</button><strong v-else>{{ row.ignored }}</strong></div>
            <div class="distribution-metric duration"><span>慢 SQL 累计耗时</span><strong>{{ formatDuration(row.total_query_time) }}</strong></div>
          </div>
          <div v-if="!loading && !distributionRows.length" class="empty-mobile">暂无治理数据</div>
        </div>
        <div v-loading="loading" class="mobile-list">
          <div v-for="row in distributionRows" :key="distributionDimension === 'group' ? row.project_group : row.owner" class="sql-card">
            <div class="sql-card-head">
              <strong>{{ distributionDimension === 'group' ? row.project_group : row.owner }}</strong>
              <button v-if="canDrillDownGroup(row)" class="distribution-drilldown" type="button" @click="openGroupDetails(row)">查看明细</button>
              <span v-else>涉及 {{ row.total }} 类 SQL</span>
            </div>
            <div class="mobile-metrics distribution-metrics">
              <span><small>待认领</small><button v-if="canDrillDownGroup(row, 'pending')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'pending')">{{ row.pending }}</button><template v-else>{{ row.pending }}</template></span>
              <span><small>治理中</small><button v-if="canDrillDownGroup(row, 'processing')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'processing')">{{ row.processing }}</button><template v-else>{{ row.processing }}</template></span>
              <span><small>已解决</small><button v-if="canDrillDownGroup(row, 'resolved')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'resolved')">{{ row.resolved }}</button><template v-else>{{ row.resolved }}</template></span>
              <span><small>已忽略</small><button v-if="canDrillDownGroup(row, 'ignored')" class="distribution-metric-action" type="button" @click="openGroupDetails(row, 'ignored')">{{ row.ignored }}</button><template v-else>{{ row.ignored }}</template></span>
              <span><small>累计耗时</small>{{ formatDuration(row.total_query_time) }}</span>
            </div>
          </div>
          <div v-if="!loading && !distributionRows.length" class="empty-mobile">暂无治理数据</div>
        </div>
      </section>

      <section class="governance-section">
        <div class="section-heading">
          <div>
            <h3>整改前后效果</h3>
            <span>以{{ governanceSummary.comparison_basis || '当前已解决状态的最后更新时间' }}为基准，对比更新前 7 天和更新后最多 7 天</span>
          </div>
          <el-select v-model="governanceEffectStatus" class="effect-filter" size="small" clearable placeholder="全部效果" aria-label="筛选整改效果" @change="resetGovernancePage">
            <el-option label="全部效果" value="" />
            <el-option label="观察中" value="observing" />
            <el-option label="已改善" value="improved" />
            <el-option label="仍需关注" value="recurring" />
          </el-select>
        </div>
        <el-table v-loading="loading" :data="governanceSummary.effects || []" class="data-table desktop-table" :empty-text="governanceEffectStatus ? '暂无符合该效果的记录' : '暂无可对比数据；历史已解决记录需重新保存治理状态'">
          <el-table-column label="SQL 模板" min-width="320">
            <template slot-scope="{ row }">
              <button class="sql-link" type="button" @click="openDetail(row)">{{ row.normalized_sql }}</button>
              <div class="sql-meta">数据库：{{ row.database_name || '-' }}</div>
            </template>
          </el-table-column>
          <el-table-column label="项目组 / 负责人" width="150">
            <template slot-scope="{ row }"><div>{{ row.project_group }}</div><small>{{ row.owner }}</small></template>
          </el-table-column>
          <el-table-column label="出现次数（前 / 后）" width="150"><template slot-scope="{ row }">{{ row.before_event_count }} / {{ row.after_event_count }}</template></el-table-column>
          <el-table-column label="累计耗时（前 / 后）" width="180"><template slot-scope="{ row }">{{ formatDuration(row.before_total_query_time) }} / {{ formatDuration(row.after_total_query_time) }}</template></el-table-column>
          <el-table-column label="观察时间" width="100"><template slot-scope="{ row }">{{ row.observed_days }} 天</template></el-table-column>
          <el-table-column label="效果" width="105"><template slot-scope="{ row }"><el-tag size="mini" :type="effectType(row.effect_status)">{{ effectLabel(row.effect_status) }}</el-tag></template></el-table-column>
        </el-table>
        <div class="mobile-list">
          <div v-for="row in governanceSummary.effects || []" :key="row.id" class="sql-card" @click="openDetail(row)">
            <div class="sql-card-head"><span>{{ row.project_group }} · {{ row.owner }}</span><el-tag size="mini" :type="effectType(row.effect_status)">{{ effectLabel(row.effect_status) }}</el-tag></div>
            <div class="mobile-sql">{{ row.normalized_sql }}</div>
            <div class="sql-meta">数据库：{{ row.database_name || '-' }}</div>
            <div class="mobile-metrics">
              <span><small>次数（前 / 后）</small>{{ row.before_event_count }} / {{ row.after_event_count }}</span>
              <span><small>耗时（前 / 后）</small>{{ formatDuration(row.before_total_query_time) }} / {{ formatDuration(row.after_total_query_time) }}</span>
            </div>
          </div>
          <div v-if="!loading && !(governanceSummary.effects || []).length" class="empty-mobile">{{ governanceEffectStatus ? '暂无符合该效果的记录' : '暂无可对比数据；历史已解决记录需重新保存治理状态' }}</div>
        </div>
        <pagination v-show="governanceSummary.effects_total" :total="governanceSummary.effects_total" :page.sync="governanceEffectsPage" :limit.sync="governanceEffectsLimit" @pagination="loadGovernance" />
      </section>
    </div>

    <el-dialog :title="detailTitle" :visible.sync="detailVisible" width="920px" custom-class="slow-query-dialog" append-to-body>
      <div v-loading="detailLoading">
        <div class="detail-overview">
          <div><span>实例 / 数据库</span><strong>{{ detail.instance_id || '-' }} / {{ detail.database_name || '-' }}</strong></div>
          <div><span>出现次数</span><strong>{{ detail.event_count || 0 }} 次 / {{ detail.active_days || 0 }} 天</strong></div>
          <div><span>平均 / 最慢</span><strong>{{ formatSeconds(detail.avg_query_time) }} / {{ formatSeconds(detail.max_query_time) }}</strong></div>
          <div><span>累计耗时</span><strong>{{ formatDuration(detail.total_query_time) }}</strong></div>
        </div>
        <h4>归一化 SQL</h4>
        <pre class="sql-code">{{ detail.normalized_sql || '-' }}</pre>
        <div class="sample-heading">
          <h4>定位样本</h4>
          <el-button v-if="detail.sample_raw_sql" type="text" size="mini" icon="el-icon-document-copy" @click="copySampleSql">复制 SQL</el-button>
        </div>
        <p v-if="detail.sample_raw_sql" class="sample-description">
          样本时间：{{ detail.sample_occurred_at || '-' }}
          <span v-if="detail.sample_stream_name"> · 日志流：{{ detail.sample_stream_name }}</span>
          <el-tag v-if="detail.sample_truncated" size="mini" type="warning">已截断（最多 64 KB）</el-tag>
        </p>
        <pre v-if="detail.sample_raw_sql" class="sql-code sample-sql-code">{{ detail.sample_raw_sql }}</pre>
        <div v-else class="sample-empty">近 30 天暂无可用原始 SQL 样本</div>
        <div class="detail-grid">
          <section>
            <h4>性能画像</h4>
            <dl>
              <dt>数据库用户</dt><dd>{{ detail.db_user || '-' }}</dd>
              <dt>最大扫描行</dt><dd>{{ formatNumber(detail.max_rows_examined) }}</dd>
              <dt>平均扫描行</dt><dd>{{ formatNumber(detail.avg_rows_examined) }}</dd>
              <dt>Kill 次数</dt><dd>{{ detail.killed_count || 0 }}</dd>
              <dt>首次 / 最近</dt><dd>{{ detail.first_seen_at || '-' }}<br>{{ detail.last_seen_at || '-' }}</dd>
            </dl>
          </section>
          <section>
            <h4>治理记录</h4>
            <el-form class="governance-form" label-position="top" size="small">
              <el-form-item label="状态"><el-select v-model="governance.status"><el-option label="待认领" value="pending" /><el-option label="治理中" value="processing" /><el-option label="已解决" value="resolved" /><el-option label="已忽略" value="ignored" /></el-select></el-form-item>
              <el-form-item label="项目组">
                <el-select v-model="governance.project_group" clearable filterable allow-create default-first-option placeholder="选择或输入项目组">
                  <el-option v-for="item in filterOptions.project_groups" :key="item" :label="item" :value="item" />
                </el-select>
              </el-form-item>
              <el-form-item label="负责人"><el-input v-model.trim="governance.owner" maxlength="100" /></el-form-item>
              <el-form-item label="备注"><el-input v-model.trim="governance.remark" type="textarea" :rows="2" maxlength="500" show-word-limit /></el-form-item>
              <el-button type="primary" icon="el-icon-check" :loading="saving" @click="saveGovernance">保存治理记录</el-button>
            </el-form>
          </section>
        </div>
        <h4>最近 5 条事件</h4>
        <el-table :data="detail.events || []" size="mini" class="sample-table" empty-text="当前时间范围无事件">
          <el-table-column prop="occurred_at" label="发生时间" min-width="155" />
          <el-table-column label="耗时" width="90"><template slot-scope="{ row }">{{ formatSeconds(row.query_time) }}</template></el-table-column>
          <el-table-column label="锁等待" width="90"><template slot-scope="{ row }">{{ formatSeconds(row.lock_time) }}</template></el-table-column>
          <el-table-column label="扫描 / 返回行" min-width="130"><template slot-scope="{ row }">{{ formatNumber(row.rows_examined) }} / {{ formatNumber(row.rows_sent) }}</template></el-table-column>
          <el-table-column label="Kill" width="70"><template slot-scope="{ row }">{{ row.killed ? '是' : '否' }}</template></el-table-column>
        </el-table>
      </div>
    </el-dialog>

    <el-dialog title="同步慢 SQL" :visible.sync="syncDialogVisible" width="520px" append-to-body>
      <el-form label-position="top" size="small">
        <el-form-item label="同步范围">
          <el-radio-group v-model="syncForm.mode">
            <el-radio label="recent">最近 {{ overview.manual_sync_minutes || 180 }} 分钟</el-radio>
            <el-radio label="previous_day">昨天完整日志</el-radio>
            <el-radio label="custom">自定义时间</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="syncForm.mode === 'custom'" label="时间范围">
          <el-date-picker
            v-model="syncForm.window"
            type="datetimerange"
            value-format="yyyy-MM-dd HH:mm:ss"
            range-separator="至"
            start-placeholder="开始时间"
            end-placeholder="结束时间"
            style="width: 100%"
          />
        </el-form-item>
        <p class="sync-window-tip">{{ syncWindowTip }}</p>
      </el-form>
      <span slot="footer">
        <el-button @click="syncDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="syncing" @click="submitSync">开始同步</el-button>
      </span>
    </el-dialog>

    <el-dialog title="同步记录" :visible.sync="syncRunsVisible" width="900px" custom-class="slow-query-dialog" append-to-body>
      <el-table v-loading="syncRunsLoading" :data="syncRuns" size="small" empty-text="暂无同步记录">
        <el-table-column prop="started_at" label="开始时间" min-width="155" />
        <el-table-column label="方式" width="85"><template slot-scope="{ row }">{{ row.trigger_type === 'scheduled' ? '定时' : row.trigger_type === 'retry' ? '补拉' : '手动' }}</template></el-table-column>
        <el-table-column label="状态" width="85"><template slot-scope="{ row }"><el-tag size="mini" :type="syncType(row.status)">{{ syncLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="同步窗口" min-width="260"><template slot-scope="{ row }">{{ row.window_start }} 至 {{ row.window_end }}</template></el-table-column>
        <el-table-column prop="fetched_count" label="获取" width="70" />
        <el-table-column prop="inserted_count" label="新增" width="70" />
        <el-table-column prop="duplicate_count" label="重复" width="70" />
        <el-table-column prop="skipped_count" label="跳过" width="70" />
        <el-table-column prop="error_message" label="错误" min-width="180" show-overflow-tooltip />
        <el-table-column v-if="isAdmin" label="操作" width="110">
          <template slot-scope="{ row }"><el-button v-if="row.status === 'failed'" type="text" size="mini" icon="el-icon-refresh" :loading="syncing" @click="retrySyncRun(row)">补拉此窗口</el-button></template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <el-dialog title="导出记录" :visible.sync="exportRunsVisible" width="900px" custom-class="slow-query-dialog" append-to-body @close="stopExportPolling">
      <el-table v-loading="exportRunsLoading" :data="exportRuns" size="small" empty-text="暂无导出记录">
        <el-table-column prop="created_by_name" label="发起人" width="110" show-overflow-tooltip />
        <el-table-column prop="started_at" label="开始时间" min-width="155" />
        <el-table-column label="状态" width="90"><template slot-scope="{ row }"><el-tag size="mini" :type="exportType(row.status)">{{ exportLabel(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="进度" width="125"><template slot-scope="{ row }">{{ row.exported_count || 0 }} / {{ row.total_count || '-' }}</template></el-table-column>
        <el-table-column label="文件大小" width="105"><template slot-scope="{ row }">{{ formatFileSize(row.file_size) }}</template></el-table-column>
        <el-table-column prop="expires_at" label="下载截止" min-width="155" />
        <el-table-column label="操作" width="100">
          <template slot-scope="{ row }"><el-button v-if="row.status === 'success'" type="text" size="mini" icon="el-icon-download" @click="downloadExport(row)">下载</el-button></template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <el-dialog title="慢 SQL 治理周报" :visible.sync="weeklyReportConfigVisible" width="520px" append-to-body>
      <el-form label-position="top" size="small">
        <el-form-item label="收件邮箱">
          <el-input v-model.trim="weeklyReportConfig.weekly_report_recipients" placeholder="多个邮箱用逗号分隔；留空则不发送" />
        </el-form-item>
        <el-form-item label="发送时间">
          <div class="weekly-report-schedule">
            <el-select v-model="weeklyReportConfig.weekly_report_day" placeholder="选择日期">
              <el-option label="每周一" value="mon" />
              <el-option label="每周二" value="tue" />
              <el-option label="每周三" value="wed" />
              <el-option label="每周四" value="thu" />
              <el-option label="每周五" value="fri" />
              <el-option label="每周六" value="sat" />
              <el-option label="每周日" value="sun" />
            </el-select>
            <el-time-select v-model="weeklyReportConfig.weekly_report_time" :picker-options="weeklyReportTimeOptions" placeholder="选择时间" />
          </div>
        </el-form-item>
        <p class="sync-window-tip">按北京时间发送近 30 天活跃慢 SQL 的项目组处理分布。需先在系统配置中启用并配置 SMTP。</p>
      </el-form>
      <span slot="footer">
        <el-button @click="weeklyReportConfigVisible = false">取消</el-button>
        <el-button type="primary" icon="el-icon-check" :loading="savingWeeklyReportConfig" @click="saveWeeklyReportConfig">保存</el-button>
      </span>
    </el-dialog>
  </div>
</template>

<script>
import * as echarts from 'echarts'
import Pagination from '@/components/Pagination'
import {
  getSlowQueries, getSlowQueryDetail, getSlowQueryFilters, getSlowQueryGovernanceSummary, getSlowQueryOverview,
  getSlowQueryWeeklyReportConfig, updateSlowQueryWeeklyReportConfig,
  refreshSlowQueryProjectGroups,
  createSlowQueryExportRun, downloadSlowQueryExportRun, getSlowQueryExportRuns,
  getSlowQuerySyncRuns, getSlowQueryTrend, startSlowQuerySync, updateSlowQueryGovernance
} from '@/api/slow-query'

export default {
  name: 'SlowQueries',
  components: { Pagination },
  data() {
    return {
      loading: false, syncing: false, saving: false, detailLoading: false, syncRunsLoading: false, refreshingProjectGroups: false, exporting: false, exportRunsLoading: false,
      activeView: 'issues',
      governancePeriod: 'quarter',
      governanceProjectGroup: '',
      governanceOwner: '',
      governanceEffectStatus: '',
      distributionDimension: 'group',
      query: { days: 7, page: 1, limit: 10, instance_id: '', database_name: '', project_group: '', status: '', keyword: '', active_days_min: 0, rank_by: 'total_time', sort_order: 'desc' },
      overview: {}, trend: [], items: [], total: 0, filterOptions: { instances: [], databases: [], owners: [], project_groups: [] },
      governanceSummary: { summary: {}, groups: [], owners: [], effects: [], effects_total: 0 },
      governanceEffectsPage: 1, governanceEffectsLimit: 10,
      requestVersion: 0, overviewRequestVersion: 0, detailRequestVersion: 0,
      trendMetric: 'event_count', chart: null, pollTimer: null, exportPollTimer: null, pageDestroyed: false,
      detailVisible: false, detail: {}, governance: { status: 'pending', project_group: '', owner: '', remark: '' },
      syncRunsVisible: false, syncRuns: [], exportRunsVisible: false, exportRuns: [],
      weeklyReportConfigVisible: false, savingWeeklyReportConfig: false,
      weeklyReportConfig: { weekly_report_recipients: '', weekly_report_day: 'mon', weekly_report_time: '10:00' },
      weeklyReportTimeOptions: { start: '00:00', step: '00:05', end: '23:55' },
      syncDialogVisible: false, syncForm: { mode: 'recent', window: [] }
    }
  },
  computed: {
    isAdmin() { return this.$store.getters.roles.includes('system_admin') },
    currentOwner() { return this.$store.getters.nickname || this.$store.getters.name || '' },
    distributionRows() {
      return this.distributionDimension === 'group'
        ? (this.governanceSummary.groups || [])
        : (this.governanceSummary.owners || [])
    },
    recurringDaysThreshold() { return Math.min(5, this.query.days) },
    summaries() {
      const governance = this.governanceSummary.summary || {}
      if (this.activeView === 'governance') {
        return [
          { label: '待认领', value: this.formatNumber(governance.pending), note: '尚未开始处理', tone: governance.pending ? 'warning' : '' },
          { label: '治理中', value: this.formatNumber(governance.processing), note: '已有负责人跟进' },
          { label: '完成观察', value: this.formatNumber(governance.completed_count), note: '完整观察 7 天后固化' },
          this.distributionDimension === 'group'
            ? { label: '未分配项目组', value: this.formatNumber(governance.unassigned_group_count), note: '待认领或治理中', tone: governance.unassigned_group_count ? 'danger' : '' }
            : { label: '未分配负责人', value: this.formatNumber(governance.unassigned_count), note: '待认领或治理中', tone: governance.unassigned_count ? 'danger' : '' },
          { label: '整改后仍出现', value: this.formatNumber(governance.recurring_count), note: '完整观察后仍出现', tone: governance.recurring_count ? 'danger' : '' },
          { label: '已改善', value: this.formatNumber(governance.improved_count), note: '完整观察 7 天后固化' }
        ]
      }
      return [
        { label: '慢 SQL 记录', value: this.formatNumber(this.overview.event_count), note: this.query.days === 1 ? '昨日完整数据' : `近 ${this.query.days} 天` },
        { label: 'SQL 类型', value: this.formatNumber(this.overview.fingerprint_count), note: '参数归一化后' },
        { label: '慢 SQL 累计耗时', value: this.formatDuration(this.overview.total_query_time), note: '慢查询耗时之和', tone: 'warning' },
        this.query.days === 1
          ? { label: '多日出现', value: '-', note: '至少需 2 天，切换近 7 天查看' }
          : { label: '多日出现', value: this.formatNumber(this.overview.recurring_count), note: this.overview.recurring_count ? `至少出现 ${this.recurringDaysThreshold} 天，点击定位` : `至少出现 ${this.recurringDaysThreshold} 天`, tone: this.overview.recurring_count ? 'danger' : '', action: this.overview.recurring_count ? 'recurring' : '' },
        { label: '待认领', value: this.formatNumber(governance.pending), note: '尚未开始处理', tone: governance.pending ? 'warning' : '' },
        { label: '治理中', value: this.formatNumber(governance.processing), note: '已有负责人跟进' }
      ]
    },
    syncStatusText() {
      const run = this.overview.latest_sync
      if (!run) return this.overview.scheduled_sync_enabled ? '尚无同步记录' : '定时同步未启用'
      if (run.status === 'running') return `正在同步：${run.started_at}`
      return `最后同步：${run.finished_at || run.started_at} · ${this.syncLabel(run.status)} · 新增 ${run.inserted_count || 0}`
    },
    syncWindowTip() {
      if (this.syncForm.mode === 'previous_day') return '按北京时间补拉昨天 00:00:00 至今天 00:00:00 的完整日志。'
      if (this.syncForm.mode === 'custom') return '仅允许最近 7 天内、最长 24 小时且结束时间不晚于当前时间的范围。'
      return `默认补拉最近 ${this.overview.manual_sync_minutes || 180} 分钟，重复日志会自动去重。`
    },
    detailTitle() { return this.detail.fingerprint ? `SQL ${this.detail.fingerprint.slice(0, 12)}` : '慢 SQL 详情' }
  },
  mounted() {
    this.loadFilters()
    this.loadAll()
    window.addEventListener('resize', this.resizeChart)
  },
  beforeDestroy() {
    this.pageDestroyed = true
    window.removeEventListener('resize', this.resizeChart)
    this.stopPolling()
    this.stopExportPolling()
    if (this.chart) this.chart.dispose()
  },
  methods: {
    loadAll() {
      const requestVersion = ++this.requestVersion
      this.loading = true
      const params = {
        days: this.query.days,
        instance_id: this.query.instance_id,
        database_name: this.query.database_name,
        project_group: this.query.project_group,
        status: this.query.status,
        keyword: this.query.keyword,
        active_days_min: this.query.active_days_min
      }
      const governanceParams = this.governanceParams()
      return Promise.all([getSlowQueryOverview(params), getSlowQueryTrend(params), this.fetchList(), getSlowQueryGovernanceSummary(governanceParams)]).then(([overview, trend, list, governance]) => {
        if (requestVersion !== this.requestVersion) return
        this.overview = overview.data || {}
        this.trend = trend.data || []
        this.items = list.items
        this.total = list.total
        this.governanceSummary = governance.data || { summary: {}, groups: [], owners: [], effects: [], effects_total: 0 }
        this.$nextTick(this.renderTrend)
        this.updatePolling()
      }).finally(() => { if (requestVersion === this.requestVersion) this.loading = false })
    },
    fetchList() {
      const params = { ...this.query, page_size: this.query.limit }
      delete params.limit
      return getSlowQueries(params).then(res => {
        return { items: res.data.items || [], total: res.data.total || 0 }
      })
    },
    loadList() {
      const requestVersion = ++this.requestVersion
      this.loading = true
      this.fetchList().then(list => {
        if (requestVersion !== this.requestVersion) return
        this.items = list.items
        this.total = list.total
      }).finally(() => { if (requestVersion === this.requestVersion) this.loading = false })
    },
    loadFilters() {
      getSlowQueryFilters().then(res => {
        this.filterOptions = { instances: [], databases: [], owners: [], project_groups: [], ...(res.data || {}) }
      })
    },
    openWeeklyReportConfig() {
      if (!this.isAdmin) return
      getSlowQueryWeeklyReportConfig().then(res => {
        const config = res.data || {}
        this.weeklyReportConfig = {
          weekly_report_recipients: config.weekly_report_recipients || '',
          weekly_report_day: config.weekly_report_day || 'mon',
          weekly_report_time: config.weekly_report_time || '10:00'
        }
        this.weeklyReportConfigVisible = true
      })
    },
    saveWeeklyReportConfig() {
      if (this.savingWeeklyReportConfig) return
      this.savingWeeklyReportConfig = true
      updateSlowQueryWeeklyReportConfig(this.weeklyReportConfig).then(res => {
        const config = res.data || {}
        this.weeklyReportConfig = {
          weekly_report_recipients: config.weekly_report_recipients || '',
          weekly_report_day: config.weekly_report_day || 'mon',
          weekly_report_time: config.weekly_report_time || '10:00'
        }
        this.$message.success(res.msg || '慢 SQL 治理周报设置已保存')
        this.weeklyReportConfigVisible = false
      }).finally(() => { this.savingWeeklyReportConfig = false })
    },
    search() {
      this.query.page = 1
      if (this.activeView === 'governance') this.resetGovernancePage()
      else this.loadAll()
    },
    changeIssuePeriod() {
      if (this.query.days === 1) this.query.active_days_min = 0
      this.search()
    },
    resetFilters() {
      this.query = { days: 7, page: 1, limit: 10, instance_id: '', database_name: '', project_group: '', status: '', keyword: '', active_days_min: 0, rank_by: 'total_time', sort_order: 'desc' }
      this.governanceProjectGroup = ''
      this.governanceOwner = ''
      this.governanceEffectStatus = ''
      this.governanceEffectsPage = 1
      if (this.activeView === 'governance') this.loadGovernance()
      else this.loadAll()
    },
    governanceParams() {
      return {
        period: this.governancePeriod,
        database_name: this.query.database_name,
        project_group: this.activeView === 'issues' ? this.query.project_group : this.governanceProjectGroup,
        owner: this.governanceOwner,
        keyword: this.query.keyword,
        effect_status: this.governanceEffectStatus,
        effects_page: this.governanceEffectsPage,
        effects_page_size: this.governanceEffectsLimit
      }
    },
    resetGovernancePage() {
      this.governanceEffectsPage = 1
      this.loadGovernance()
    },
    loadGovernance() {
      const requestVersion = ++this.requestVersion
      this.loading = true
      return getSlowQueryGovernanceSummary(this.governanceParams()).then(res => {
        if (requestVersion !== this.requestVersion) return
        this.governanceSummary = res.data || { summary: {}, groups: [], owners: [], effects: [], effects_total: 0 }
      }).finally(() => { if (requestVersion === this.requestVersion) this.loading = false })
    },
    showMine() {
      this.governanceProjectGroup = ''
      this.governanceOwner = this.currentOwner
      this.resetGovernancePage()
    },
    canDrillDownGroup(row, status = '') {
      const count = status ? row[status] : row.total
      return this.distributionDimension === 'group' && count > 0 && row.project_group !== '未分配项目组'
    },
    openGroupDetails(row, status = '') {
      if (!this.canDrillDownGroup(row, status)) return
      this.query.days = 30
      this.query.page = 1
      this.query.project_group = row.project_group
      this.query.status = status
      this.query.active_days_min = 0
      this.query.rank_by = 'total_time'
      this.query.sort_order = 'desc'
      this.activeView = 'issues'
      this.loadAll().then(() => {
        this.$nextTick(() => this.$refs.rankingSection && this.$refs.rankingSection.scrollIntoView({ behavior: 'smooth', block: 'start' }))
      })
    },
    applySummaryAction(action) {
      if (action !== 'recurring') return
      this.query.page = 1
      this.query.active_days_min = this.recurringDaysThreshold
      this.query.rank_by = 'active_days'
      this.loadAll().then(() => {
        this.$nextTick(() => this.$refs.rankingSection && this.$refs.rankingSection.scrollIntoView({ behavior: 'smooth', block: 'start' }))
      })
    },
    clearRecurringFilter() {
      this.query.page = 1
      this.query.active_days_min = 0
      this.loadAll()
    },
    exportRanking() {
      if (this.exporting || !this.total) return
      this.exporting = true
      const data = {
        days: this.query.days,
        instance_id: this.query.instance_id,
        database_name: this.query.database_name,
        project_group: this.query.project_group,
        status: this.query.status,
        keyword: this.query.keyword,
        active_days_min: this.query.active_days_min,
        rank_by: this.query.rank_by,
        sort_order: this.query.sort_order
      }
      createSlowQueryExportRun(data).then(res => {
        this.$message.success(res.msg)
        this.exportRunsVisible = true
        return this.loadExportRuns()
      }).catch(() => {}).finally(() => { this.exporting = false })
    },
    openExportRuns() {
      this.exportRunsVisible = true
      this.loadExportRuns()
    },
    loadExportRuns() {
      this.exportRunsLoading = true
      return getSlowQueryExportRuns({ page: 1, page_size: 20 }).then(res => {
        this.exportRuns = (res.data && res.data.items) || []
      }).finally(() => {
        this.exportRunsLoading = false
        this.updateExportPolling()
      })
    },
    startExportPolling() {
      this.stopExportPolling()
      this.exportPollTimer = setTimeout(() => this.loadExportRuns(), 2000)
    },
    stopExportPolling() {
      if (this.exportPollTimer) clearTimeout(this.exportPollTimer)
      this.exportPollTimer = null
    },
    updateExportPolling() {
      const active = this.exportRuns.some(item => item.status === 'queued' || item.status === 'running')
      if (!this.pageDestroyed && this.exportRunsVisible && active) this.startExportPolling()
      else this.stopExportPolling()
    },
    downloadExport(row) {
      downloadSlowQueryExportRun(row.id).then(response => {
        const url = URL.createObjectURL(new Blob([response.data], { type: 'text/csv;charset=utf-8' }))
        const link = document.createElement('a')
        link.href = url
        link.download = row.file_name || `慢SQL排行_${row.id}.csv`
        document.body.appendChild(link)
        link.click()
        document.body.removeChild(link)
        window.setTimeout(() => URL.revokeObjectURL(url), 0)
      }).catch(() => { this.$message.error('下载失败，文件可能已过期') })
    },
    changeRankingSort({ prop, order }) {
      const rankBy = {
        event_count: 'count',
        total_query_time: 'total_time',
        max_query_time: 'max_time',
        max_rows_examined: 'rows',
        active_days: 'active_days',
        killed_count: 'killed'
      }[prop]
      if (!rankBy) return
      this.query.page = 1
      if (!order) {
        this.query.rank_by = 'total_time'
        this.query.sort_order = 'desc'
      } else {
        this.query.rank_by = rankBy
        this.query.sort_order = order === 'ascending' ? 'asc' : 'desc'
      }
      this.loadList()
    },
    changeView() { if (this.activeView === 'issues') this.$nextTick(this.renderTrend) },
    openSyncDialog() {
      if (!this.isAdmin || this.syncing) return
      this.syncForm = { mode: 'recent', window: [] }
      this.syncDialogVisible = true
    },
    refreshProjectGroups() {
      if (!this.isAdmin || this.refreshingProjectGroups) return
      this.$confirm('将按应用服务维护的数据库补齐未认领、未人工维护的慢 SQL 项目组；不会改动负责人、治理状态或已治理记录。', '刷新项目组归属', { type: 'warning' }).then(() => {
        this.refreshingProjectGroups = true
        return refreshSlowQueryProjectGroups()
      }).then(res => {
        this.$message.success(res.msg)
        this.loadFilters()
        this.loadAll()
      }).catch(() => {}).finally(() => { this.refreshingProjectGroups = false })
    },
    submitSync() {
      if (!this.isAdmin || this.syncing) return
      const payload = { mode: this.syncForm.mode }
      if (payload.mode === 'custom') {
        if (!this.syncForm.window || this.syncForm.window.length !== 2) {
          this.$message.warning('请选择同步时间范围')
          return
        }
        payload.window_start = this.syncForm.window[0]
        payload.window_end = this.syncForm.window[1]
      }
      this.syncing = true
      startSlowQuerySync(payload).then(res => {
        this.$message.success(res.msg)
        this.syncDialogVisible = false
        this.refreshOverview()
      }).catch(() => {
      }).finally(() => {
        this.syncing = false
      })
    },
    refreshOverview() {
      const requestVersion = ++this.overviewRequestVersion
      const days = this.query.days
      return getSlowQueryOverview({ days }).then(res => {
        if (requestVersion !== this.overviewRequestVersion || days !== this.query.days) return
        const previous = this.overview.latest_sync
        this.overview = res.data || {}
        const current = this.overview.latest_sync
        const newTerminalRun = current && current.status !== 'running' && (
          !previous || previous.id !== current.id || previous.status === 'running'
        )
        if (newTerminalRun) {
          this.loadFilters()
          this.loadAll()
        }
      }).finally(() => this.updatePolling())
    },
    startPolling() { this.stopPolling(); this.pollTimer = setTimeout(this.refreshOverview, 10000) },
    stopPolling() { if (this.pollTimer) clearTimeout(this.pollTimer); this.pollTimer = null },
    updatePolling() {
      if (!this.pageDestroyed && this.overview.latest_sync && this.overview.latest_sync.status === 'running') this.startPolling()
      else this.stopPolling()
    },
    openDetail(row) {
      const requestVersion = ++this.detailRequestVersion
      this.detailVisible = true
      this.detailLoading = true
      getSlowQueryDetail(row.id, { days: this.query.days }).then(res => {
        if (requestVersion !== this.detailRequestVersion) return
        this.detail = res.data || {}
        this.governance = { status: this.detail.governance_status || 'pending', project_group: this.detail.project_group || '', owner: this.detail.owner || '', remark: this.detail.remark || '' }
      }).finally(() => { if (requestVersion === this.detailRequestVersion) this.detailLoading = false })
    },
    copySampleSql() {
      const sql = this.detail.sample_raw_sql
      if (!sql) return
      const copied = () => this.$message.success('SQL 已复制')
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(sql).then(copied).catch(() => this.copySampleSqlFallback(sql, copied))
        return
      }
      this.copySampleSqlFallback(sql, copied)
    },
    copySampleSqlFallback(sql, done) {
      const textarea = document.createElement('textarea')
      textarea.value = sql
      textarea.setAttribute('readonly', '')
      textarea.style.cssText = 'left:-9999px;position:fixed;top:0'
      document.body.appendChild(textarea)
      textarea.select()
      const copied = document.execCommand('copy')
      document.body.removeChild(textarea)
      if (copied) done()
      else this.$message.error('复制失败，请手动复制 SQL')
    },
    saveGovernance() {
      this.saving = true
      updateSlowQueryGovernance(this.detail.id, this.governance).then(res => {
        this.$message.success(res.msg)
        this.detail.governance_status = this.governance.status
        this.detail.project_group = this.governance.project_group
        this.detail.owner = this.governance.owner
        this.detail.remark = this.governance.remark
        this.loadAll()
      }).finally(() => { this.saving = false })
    },
    openSyncRuns() {
      this.syncRunsVisible = true
      this.syncRunsLoading = true
      getSlowQuerySyncRuns({ page: 1, page_size: 20 }).then(res => { this.syncRuns = res.data.items || [] }).finally(() => { this.syncRunsLoading = false })
    },
    retrySyncRun(row) {
      if (!this.isAdmin || this.syncing) return
      this.$confirm(`补拉 ${row.window_start} 至 ${row.window_end} 的失败窗口？重复日志会自动去重。`, '补拉失败窗口', { type: 'warning' }).then(() => {
        this.syncing = true
        return startSlowQuerySync({ mode: 'retry', retry_run_id: row.id })
      }).then(res => {
        this.$message.success(res.msg)
        this.openSyncRuns()
        this.refreshOverview()
      }).catch(() => {}).finally(() => { this.syncing = false })
    },
    renderTrend() {
      if (!this.$refs.trendChart) return
      if (!this.chart) this.chart = echarts.init(this.$refs.trendChart)
      const meta = {
        event_count: { name: '慢 SQL 数量', unit: '条', color: '#2878bd' },
        total_query_time: { name: '累计耗时', unit: '秒', color: '#d88913' },
        killed_count: { name: '被 Kill', unit: '次', color: '#d94b3d' }
      }[this.trendMetric]
      this.chart.setOption({
        color: [meta.color],
        grid: { left: 14, right: 18, top: 24, bottom: 8, containLabel: true },
        tooltip: { trigger: 'axis', formatter: params => `${params[0].axisValue}<br>${meta.name}：${params[0].value} ${meta.unit}` },
        xAxis: { type: 'category', boundaryGap: false, data: this.trend.map(item => item.date.slice(5)), axisLine: { lineStyle: { color: '#dfe5ed' }}, axisLabel: { color: '#7b8798' }},
        yAxis: { type: 'value', minInterval: this.trendMetric === 'total_query_time' ? 0 : 1, splitLine: { lineStyle: { color: '#eef1f5' }}, axisLabel: { color: '#7b8798' }},
        series: [{ name: meta.name, type: 'line', smooth: true, symbolSize: 6, data: this.trend.map(item => item[this.trendMetric]), areaStyle: { color: meta.color, opacity: 0.08 }, lineStyle: { width: 2 }}]
      }, true)
    },
    resizeChart() { if (this.chart) this.chart.resize() },
    tableIndex(index) { return (this.query.page - 1) * this.query.limit + index + 1 },
    statusLabel(value) { return ({ pending: '待认领', processing: '治理中', resolved: '已解决', ignored: '已忽略' })[value] || value || '-' },
    statusType(value) { return ({ pending: 'warning', processing: '', resolved: 'success', ignored: 'info' })[value] || 'info' },
    effectLabel(value) { return ({ observing: '观察中', improved: '已改善', recurring: '仍需关注' })[value] || value || '-' },
    effectType(value) { return ({ observing: 'info', improved: 'success', recurring: 'danger' })[value] || 'info' },
    syncLabel(value) { return ({ running: '同步中', success: '成功', failed: '失败' })[value] || value || '-' },
    syncType(value) { return ({ running: 'warning', success: 'success', failed: 'danger' })[value] || 'info' },
    exportLabel(value) { return ({ queued: '排队中', running: '生成中', success: '已完成', failed: '失败', expired: '已过期' })[value] || value || '-' },
    exportType(value) { return ({ queued: 'warning', running: 'warning', success: 'success', failed: 'danger', expired: 'info' })[value] || 'info' },
    formatFileSize(value) {
      const bytes = Number(value || 0)
      if (!bytes) return '-'
      if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
      return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
    },
    formatNumber(value) { return Number(value || 0).toLocaleString('zh-CN') },
    formatSeconds(value) { return `${Number(value || 0).toFixed(2)} 秒` },
    formatDuration(value) {
      const seconds = Number(value || 0)
      if (seconds < 60) return `${seconds.toFixed(1)} 秒`
      if (seconds < 3600) return `${(seconds / 60).toFixed(1)} 分钟`
      return `${(seconds / 3600).toFixed(1)} 小时`
    }
  }
}
</script>

<style scoped>
.slow-query-page { color: #303b4f; }
.distribution-actions { align-items: center; display: flex; gap: 8px; }
.weekly-report-schedule { display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
.weekly-report-schedule .el-select, .weekly-report-schedule .el-date-editor { width: 100%; }
.slow-query-heading { gap: 24px; }
.view-tabs { margin-bottom: 14px; }
.view-tabs ::v-deep .el-tabs__header { margin-bottom: 0; }
.heading-actions, .section-heading, .sql-card-head { align-items: center; display: flex; }
.heading-actions { gap: 12px; }
.heading-actions .el-button { margin-left: 0; }
.freshness { color: #8492a6; display: flex; flex-direction: column; font-size: 12px; line-height: 1.65; max-width: 360px; text-align: right; }
.sync-error { color: #d94b3d; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.summary-strip { background: #fff; border: 1px solid #e7ebf0; display: grid; grid-template-columns: repeat(6, minmax(120px, 1fr)); margin-bottom: 18px; }
.summary-item { border-right: 1px solid #edf0f5; min-width: 0; padding: 15px 18px; }
.summary-item:last-child { border-right: 0; }
.summary-item span, .summary-item small { color: #8492a6; display: block; font-size: 12px; }
.summary-item strong { color: #253858; display: block; font-size: 22px; font-weight: 600; line-height: 1.5; }
.summary-item strong.warning { color: #b56b00; }
.summary-item strong.danger, .danger { color: #d94b3d; }
.summary-action { appearance: none; background: #fff; border: 0; border-right: 1px solid #edf0f5; cursor: pointer; font: inherit; text-align: left; }
.summary-action:hover, .summary-action:focus { background: #f7fbff; outline: 0; }
.summary-action:focus-visible { box-shadow: inset 0 0 0 2px #409eff; }
.filter-toolbar { align-items: center; display: grid; gap: 10px; grid-template-columns: auto 165px 165px 165px minmax(240px, 1fr) auto; }
.filter-toolbar.governance-toolbar { grid-template-columns: auto 145px 145px 145px minmax(220px, 1fr) auto; }
.filter-toolbar .el-input, .filter-toolbar .el-select { max-width: none; min-width: 0; width: 100%; }
.filter-actions { display: flex; gap: 8px; justify-content: flex-end; }
.filter-actions .el-button { margin-left: 0; }
.slow-query-page ::v-deep .el-table th > .cell { white-space: nowrap; }
.analysis-band, .ranking-section { background: #fff; border-top: 1px solid #e7ebf0; margin-top: 18px; padding-top: 18px; }
.governance-section { background: #fff; border-top: 1px solid #e7ebf0; margin-top: 18px; padding-top: 18px; }
.section-heading { justify-content: space-between; margin-bottom: 12px; }
.section-heading h3 { color: #253858; font-size: 16px; margin: 0 0 5px; }
.section-heading span, .sql-meta { color: #8492a6; font-size: 12px; }
.effect-filter { flex-shrink: 0; margin-left: 16px; width: 160px; }
.trend-chart { height: 200px; width: 100%; }
.ranking-heading { margin-bottom: 14px; }
.export-actions { display: flex; gap: 8px; }
.export-actions .el-button { margin-left: 0; }
.recurring-filter { margin-left: 8px; vertical-align: 1px; }
.sql-link { background: none; border: 0; color: #2574c7; cursor: pointer; display: -webkit-box; font: inherit; line-height: 1.45; overflow: hidden; padding: 0; text-align: left; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.sql-link:hover { color: #409eff; }
.sql-meta { margin-top: 4px; }
.data-table small { color: #8492a6; display: block; margin-top: 3px; }
.distribution-list { background: #fff; border-top: 1px solid #e7ebf0; }
.distribution-row { align-items: center; border-bottom: 1px solid #e7ebf0; display: grid; grid-template-columns: 260px repeat(4, minmax(100px, 1fr)) minmax(180px, 1.4fr); min-height: 72px; }
.distribution-name { border-right: 1px solid #eef1f5; display: flex; flex-direction: column; gap: 5px; padding: 12px 14px; }
.distribution-name strong, .distribution-metric strong { color: #33415c; font-size: 14px; font-weight: 500; }
.distribution-name span, .distribution-metric span { color: #8492a6; font-size: 12px; }
.distribution-drilldown { align-self: flex-start; background: none; border: 0; color: #2574c7; cursor: pointer; font: inherit; font-size: 12px; padding: 0; text-align: left; }
.distribution-drilldown:hover, .distribution-drilldown:focus { color: #409eff; outline: 0; text-decoration: underline; }
.distribution-drilldown:focus-visible { box-shadow: 0 0 0 2px #409eff; }
.distribution-metric-action { background: none; border: 0; color: #2574c7; cursor: pointer; font: inherit; font-size: 14px; font-weight: 500; padding: 0; text-align: left; }
.distribution-metric-action:hover, .distribution-metric-action:focus { color: #409eff; outline: 0; text-decoration: underline; }
.distribution-metric-action:focus-visible { box-shadow: 0 0 0 2px #409eff; }
.distribution-metric { align-items: flex-start; border-right: 1px solid #eef1f5; display: flex; flex-direction: column; gap: 5px; padding: 12px 14px; }
.distribution-metric.duration { border-right: 0; }
.mobile-list { display: none; }
.detail-overview { background: #f7f9fc; border: 1px solid #e7ebf0; display: grid; grid-template-columns: repeat(4, 1fr); margin-bottom: 18px; }
.detail-overview > div { border-right: 1px solid #e7ebf0; padding: 12px; }
.detail-overview > div:last-child { border-right: 0; }
.detail-overview span, .detail-overview strong { display: block; }
.detail-overview span { color: #8492a6; font-size: 12px; margin-bottom: 5px; }
.detail-overview strong { color: #33415c; font-size: 13px; }
h4 { color: #33415c; font-size: 14px; margin: 18px 0 9px; }
.sample-heading { align-items: center; display: flex; justify-content: space-between; margin-top: 18px; }
.sample-heading h4 { margin: 0 0 9px; }
.sample-heading .el-button { margin-bottom: 9px; }
.sample-description { color: #8492a6; font-size: 12px; line-height: 1.6; margin: 0 0 8px; }
.sample-description .el-tag { margin-left: 8px; vertical-align: 1px; }
.sample-empty { background: #f7f9fc; border: 1px solid #e7ebf0; color: #8492a6; font-size: 13px; padding: 12px 14px; }
.sql-code { background: #1f2d35; color: #d8e2ea; font-family: Consolas, Monaco, monospace; font-size: 13px; line-height: 1.65; margin: 0; max-height: min(160px, 18vh); overflow: auto; padding: 12px 14px; white-space: pre-wrap; word-break: break-word; }
.sample-sql-code { max-height: min(220px, 26vh); }
.detail-grid { display: grid; gap: 18px; grid-template-columns: 1fr 1fr; }
.detail-grid section { min-width: 0; }
.detail-grid dl { display: grid; font-size: 13px; gap: 9px 14px; grid-template-columns: 105px 1fr; margin: 0; }
.detail-grid dt { color: #8492a6; }
.detail-grid dd { color: #33415c; margin: 0; }
.detail-grid .el-select { width: 100%; }
.governance-form { display: grid; gap: 0 12px; grid-template-columns: 1fr 1fr; }
.governance-form .el-form-item { margin-bottom: 10px; }
.governance-form .el-form-item:nth-child(3), .governance-form .el-form-item:nth-child(4), .governance-form .el-button { grid-column: 1 / -1; }
.governance-form .el-form-item__label { line-height: 24px; padding: 0; }
.empty-mobile { color: #909399; padding: 28px; text-align: center; }

@media (max-width: 1280px) {
  .filter-toolbar { grid-template-columns: auto repeat(3, minmax(130px, 1fr)); }
  .filter-toolbar > .el-input { grid-column: 1 / span 3; }
  .filter-toolbar > .filter-actions { grid-column: 4; }
  .filter-toolbar.governance-toolbar { grid-template-columns: auto repeat(3, minmax(130px, 1fr)); }
  .governance-toolbar > .el-input { grid-column: 1 / span 3; }
  .governance-toolbar > .filter-actions { grid-column: 4; }
}

@media (max-width: 900px) {
  .slow-query-page { padding: 14px; }
  .slow-query-heading, .heading-actions, .section-heading, .distribution-actions { align-items: stretch; flex-direction: column; }
  .effect-filter { margin: 10px 0 0; width: 100%; }
  .weekly-report-schedule { grid-template-columns: 1fr; }
  .heading-actions { gap: 9px; width: 100%; }
  .heading-actions .el-button { min-height: 40px; width: 100%; }
  .freshness { max-width: none; text-align: left; }
  .summary-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .summary-item { border-bottom: 1px solid #edf0f5; padding: 12px; }
  .summary-item:nth-child(2n) { border-right: 0; }
  .summary-item:nth-last-child(-n+2) { border-bottom: 0; }
  .filter-toolbar, .filter-toolbar.governance-toolbar { align-items: stretch; display: grid; grid-template-columns: 1fr; }
  .filter-toolbar > .el-input, .filter-toolbar > .filter-actions { grid-column: auto; }
  .filter-toolbar .el-input, .filter-toolbar .el-select { max-width: none; width: 100%; }
  .slow-query-page .filter-toolbar > .el-select { max-width: none; width: 100%; }
  .slow-query-page .filter-toolbar ::v-deep .el-select .el-input { width: 100%; }
  .filter-toolbar ::v-deep .el-radio-group { display: flex; }
  .filter-toolbar ::v-deep .el-radio-button { flex: 1; }
  .filter-toolbar ::v-deep .el-radio-button__inner { width: 100%; }
  .filter-actions { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .filter-actions .el-button { overflow: hidden; padding-left: 8px; padding-right: 8px; }
  .section-heading { gap: 10px; }
  .section-heading ::v-deep .el-radio-group { display: grid; grid-template-columns: repeat(3, 1fr); }
  .section-heading ::v-deep .el-radio-button__inner { overflow: hidden; text-overflow: ellipsis; width: 100%; }
  .trend-chart { height: 230px; }
  .desktop-table { display: none; }
  .mobile-list { display: block; }
  .sql-card { border-bottom: 1px solid #e7ebf0; cursor: pointer; padding: 14px 2px; }
  .sql-card:first-child { border-top: 1px solid #e7ebf0; }
  .sql-card-head { color: #8492a6; justify-content: space-between; margin-bottom: 9px; }
  .mobile-sql { color: #2574c7; display: -webkit-box; font-size: 14px; line-height: 1.55; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 3; }
  .mobile-metrics { display: grid; gap: 10px; grid-template-columns: repeat(2, minmax(0, 1fr)); margin-top: 13px; }
  .mobile-metrics span { color: #33415c; font-size: 13px; }
  .mobile-metrics small { color: #8492a6; display: block; font-size: 11px; margin-bottom: 3px; }
  .distribution-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

@media (max-width: 760px) {
  .detail-overview, .detail-grid { grid-template-columns: 1fr; }
  .detail-overview > div { border-bottom: 1px solid #e7ebf0; border-right: 0; }
  .detail-overview > div:last-child { border-bottom: 0; }
  .sample-table { overflow-x: auto; }
  .governance-form { grid-template-columns: 1fr; }
  .governance-form .el-form-item, .governance-form .el-button { grid-column: auto; }
}
</style>

<style>
.slow-query-dialog { margin: 4vh auto 0 !important; max-height: 92vh; max-width: 920px; width: calc(100% - 32px) !important; }
.slow-query-dialog .el-dialog__body { max-height: calc(92vh - 72px); overflow-y: auto; padding-bottom: 20px; }
@media (max-width: 760px) {
  .slow-query-dialog { margin-top: 5vh !important; }
  .slow-query-dialog .el-dialog__body { padding: 10px 14px 18px; }
}
</style>
