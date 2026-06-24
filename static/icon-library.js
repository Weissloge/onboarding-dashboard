/**
 * 崩铁贴纸图标库 — 同步 lookup，manifest.json 为完整目录
 */
(function (global) {
  var BASE = '/static/icon-library/icons/';
  var ICONS = {
    'section.logo': { file: 'logo-numby.png', label: '工作看板', tags: ['nav', 'brand', 'logo'] },
    'section.goals': { file: 'goals-confident.png', label: '目标', tags: ['nav', 'section', 'menu'] },
    'section.todos': { file: 'todos-clipboard.png', label: '待办', tags: ['nav', 'section', 'menu'] },
    'section.communication': { file: 'comm-heart.png', label: '沟通', tags: ['nav', 'section', 'menu'] },
    'section.intel': { file: 'intel-hack.png', label: '资讯', tags: ['nav', 'section', 'menu'] },
    'section.knowledge': { file: 'kb-books.png', label: '知识库', tags: ['nav', 'section', 'menu'] },
    'section.ai': { file: 'ai-pom.png', label: 'AI工作助手', tags: ['nav', 'ai', 'chat'] },
    'goal.quarterly': { file: 'goals-confident.png', label: '季度目标', tags: ['goal', 'level'] },
    'goal.monthly': { file: 'goals-focus.png', label: '月度目标', tags: ['goal', 'level'] },
    'goal.short_term': { file: 'goals-point.png', label: '短期目标', tags: ['goal', 'level'] },
    'status.done': { file: 'status-ok.png', label: '已完成', tags: ['status', 'todo'] },
    'status.blocked': { file: 'status-no.png', label: '阻塞', tags: ['status', 'todo'] },
    'status.active': { file: 'goals-point.png', label: '进行中', tags: ['status', 'todo'] },
    'status.pending': { file: 'goals-focus.png', label: '待开始', tags: ['status', 'todo'] },
    'priority.urgent': { file: 'misc-blade-slash.png', label: '紧急', tags: ['priority'] },
    'priority.high': { file: 'goals-point.png', label: '高', tags: ['priority'] },
    'priority.medium': { file: 'goals-focus.png', label: '中', tags: ['priority'] },
    'priority.low': { file: 'status-ok.png', label: '低', tags: ['priority'] },
    'domain.work': { file: 'intel-hack.png', label: '工作', tags: ['domain'] },
    'domain.life': { file: 'comm-heart.png', label: '生活', tags: ['domain'] },
    'domain.learning': { file: 'kb-books.png', label: '学习', tags: ['domain'] },
    'intel.tier.work': { file: 'intel-hack.png', label: '工作·行业', tags: ['intel', 'tier'] },
    'intel.tier.company': { file: 'goals-confident.png', label: '公司', tags: ['intel', 'tier'] },
    'intel.tier.life': { file: 'comm-heart.png', label: '生活', tags: ['intel', 'tier'] },
    'kb.external': { file: 'misc-cat-danheng.png', label: '外部文档', tags: ['kb', 'tier'] },
    'kb.feishu_cloud': { file: 'goals-focus.png', label: '飞书文档', tags: ['kb', 'tier'] },
    'kb.feishu_wiki': { file: 'kb-books.png', label: '飞书知识库', tags: ['kb', 'tier'] },
    'kb.output': { file: 'todos-clipboard.png', label: '产出', tags: ['kb', 'tier'] },
    'comm.tab.high': { file: 'goals-confident.png', label: '重点对话', tags: ['comm', 'tab'] },
    'comm.tab.group': { file: 'misc-overwhelmed.png', label: '群聊', tags: ['comm', 'tab'] },
    'comm.tab.email': { file: 'todos-clipboard.png', label: '邮件', tags: ['comm', 'tab'] },
    'comm.purpose.notify': { file: 'ai-pom.png', label: '通知', tags: ['comm', 'purpose'] },
    'comm.purpose.task': { file: 'todos-clipboard.png', label: '任务', tags: ['comm', 'purpose'] },
    'comm.purpose.consult': { file: 'kb-books.png', label: '咨询', tags: ['comm', 'purpose'] },
    'comm.purpose.marketing': { file: 'comm-heart.png', label: '营销', tags: ['comm', 'purpose'] },
    'comm.purpose.unclassified': { file: 'mascot-trashcat.png', label: '未分类', tags: ['comm', 'purpose'] },
    'misc.trashcat': { file: 'mascot-trashcat.png', label: '垃圾桶猫', tags: ['misc', 'mascot'] },
    'misc.blade-slash': { file: 'misc-blade-slash.png', label: '刃·斩', tags: ['misc'] },
    'misc.overwhelmed': { file: 'misc-overwhelmed.png', label: '过载', tags: ['misc'] },
    'misc.cat-danheng': { file: 'misc-cat-danheng.png', label: '丹恒猫', tags: ['misc'] },
    'misc.blade-cake': { file: 'misc-blade-cake.png', label: '刃·蛋糕', tags: ['misc'] }
  };

  function entry(id) {
    return ICONS[id] || null;
  }

  function url(id) {
    var e = entry(id);
    return e ? BASE + e.file : BASE + 'logo-numby.png';
  }

  function label(id) {
    var e = entry(id);
    return e ? e.label || id : id;
  }

  function tags(id) {
    var e = entry(id);
    return e && e.tags ? e.tags.slice() : [];
  }

  function ids() {
    return Object.keys(ICONS);
  }

  function byTag(tag) {
    return ids().filter(function (id) {
      return tags(id).indexOf(tag) >= 0;
    });
  }

  global.IconLibrary = {
    BASE: BASE,
    icons: ICONS,
    entry: entry,
    url: url,
    label: label,
    tags: tags,
    ids: ids,
    byTag: byTag,
    load: function () { return Promise.resolve({ icons: ICONS, basePath: BASE }); }
  };
})(window);
