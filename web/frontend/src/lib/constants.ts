export const NAV: readonly [string, string, string][] = [
  ['overview', '總覽', '◎'],
  ['people', '人物', '☺'],
  ['manual', '說明書', '✦'],
  ['timeline', '時間軸', '☰'],
  ['map', '地圖', '⌖'],
  ['graph', '關係圖', '✳'],
  ['chat', '對話', '✉'],
];

export const MORE_NAV: readonly [string, string, string?][] = [
  ['status', '我的現況'],
  ['friends', '朋友聊天', 'friends'],
  ['google', 'Google 紀錄', 'google'],
  ['health', '健康', 'health'],
  ['music', '音樂', 'music'],
  ['models', '模型設定'],
  ['progress', '萃取進度'],
];

export const REL_COLOR: Record<string, string> = {
  '摯友': '#38bdf8',
  '前女友': '#f43f5e',
  '曖昧對象': '#f59e0b',
  '暗戀對象': '#ec4899',
  '家人': '#10b981',
  '同學': '#818cf8',
  '遊戲開黑搭子': '#22d3ee',
  '同事': '#a78bfa',
  '點頭之交': '#64748b',
  '老師': '#eab308',
  '上司': '#fb923c',
  '學長/姐': '#14b8a6',
  '學弟/妹': '#84cc16',
  '事務往來': '#94a3b8',
  '其他': '#78716c',
  '朋友': '#60a5fa',
  '交友軟體認識': '#fb7185',
  '': '#475569',
};

export const REL_CHOICES = [
  '前女友', '摯友', '朋友', '曖昧對象', '暗戀對象', '交友軟體認識',
  '同學', '學長/姐', '學弟/妹', '社團夥伴', '遊戲開黑搭子', '老師',
  '同事', '上司', '家人', '點頭之交', '事務往來', '其他',
];

export const DEFAULT_PERIODS = ['國小', '國中', '高中', '大學', '碩士及以後'];

export const PLATFORM: Record<string, string> = {
  facebook: 'FB',
  instagram: 'IG',
  discord: 'DC',
  line: 'LINE',
  line_txt: 'LINE',
};

export const KIND_COLOR: Record<string, string> = {
  '家': '#38bdf8',
  '大學': '#34d399',
  '高中': '#fbbf24',
  '國中': '#fb923c',
  '實習': '#fb7185',
  '親戚家': '#a78bfa',
  '交通': '#94a3b8',
};

export const L3Q: readonly [string, string][] = [
  ['care', '在意什麼'],
  ['close', '對親近的人'],
  ['conflict', '衝突與壓力'],
  ['decide', '做決定'],
  ['audience', '對不同人說話'],
  ['love', '感情'],
  ['work', '工作'],
  ['research', '學習與研究'],
];

export const MR_ORDER = ['openai', 'openrouter', 'anthropic', 'gemini', 'ollama', 'custom'];
