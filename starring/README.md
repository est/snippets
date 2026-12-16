# 观影群星谱 · 增量长卷 Demo

把「看过的影视角色」一张一张添进一条会变长的明星海报里：新角色从下方入场，灯光聚焦、NEW 星标、进度条与计数同步更新，长卷自动向右延伸并滚动到新成员。

![preview](preview.avif)

加入第 4 位时的增量效果（其余角色变暗、新角色聚光 + NEW 星标）：

![preview add](preview-add.avif)

## 运行

静态页面，无构建、无依赖：

```bash
python -m http.server 8811 --bind 127.0.0.1
# 打开 http://127.0.0.1:8811/
```

也可以直接双击 `index.html`（推荐用本地服务器，避免个别浏览器对本地 SVG 图片的限制）。

## 可以玩什么

- **＋ 再添一位**：按顺序加入下一位角色，观察入场动画、NEW 星标、聚光灯、自动滚动。
- **一键铺满**：连续加入剩余角色，看长卷一路生长。
- **重置**：回到最初三位，重新体验增量过程。
- **悬停 / Tab 聚焦**：当前角色升到最前，其他人变暗，名字浮签跟随。
- **点击 / Enter**：翻开一张「观影档案」小票（作品、年份、评分、观看日期、短评）。
- **横向滚动**：角色站满后，整条长卷可以左右拖动。

## 技术要点

这个 demo 就是上一轮讨论的「分层透明图 + SVG」落地版：

| 问题 | 做法 |
|---|---|
| 遮挡 | 每个角色是一个 `<g transform>`，按 `z` 排序绘制；悬停时把节点移到末尾抬到最前，离开后按 `z` 恢复 |
| 点击命中 | 每个角色用从 alpha 通道提取的剪影生成 `<clipPath>`，透明区域严格不吃点击，邻居伸过来的手臂也不会抢事件 |
| 增量 | 所有内容由 `data.js` 的记录数组驱动；加一位 = 多一条数据 + 一个 `<g>`，宽度按已用槽位重算 |
| 响应式 | 固定设计坐标系 `viewBox`（高 760，底线 690），角色按百分比/高度缩放；舞台上所有间距用同一套坐标，任意屏宽一致 |
| 悬停提层 | `pointerenter` 时 `appendChild` 到角色层末尾；`pointerleave` 时按照 `data-z` 重排。DOM 顺序就是绘制顺序 |
| 入场动效 | Web Animations API：从下方 100px 升起 + 轻微回弹；配合 NEW 星标和聚光灯 class |
| 观影档案 | 单条记录里带齐作品元数据，点击角色弹出一张可读的小票，不跳页 |

相关文件：

- `data.js`：9 条虚构观影记录 + 舞台槽位 `{ cx, h, z }`。
- `assets/chars.js`：由 `scripts/process.py` 生成，包含每张立绘的尺寸和剪影 path。
- `app.js`：渲染、增量、悬停、弹层、重置。
- `styles.css`：舞台、影院灯、票根卡片和动效。

## 插画与抠图流水线

9 位角色是 AI 生成的原创风格化插画（不是剧照，也不追求演员本人肖像），统一成复古电影海报的粗描边 + 深蓝/奶油/金色主题，方便混进同一条长卷。

```bash
python scripts/process.py
```

脚本会：

1. 读取 `assets/raw/*.png`（纯色绿幕背景 + 轻微纸张纹理）；
2. 估算背景色、按「绿色优势」算 alpha、去绿边、清理小噪点；
3. 裁到人物包围盒，生成透明 WebP（高 840px）；
4. 从 alpha 提取外轮廓并简化，输出 `<clipPath>` 用的 path；
5. 写出 `assets/chars.js`。

如果想换成真实剧照或自己画的角色：

1. 抠出带 alpha 的 PNG/WebP（`rembg` / BiRefNet / SAM 都行）；
2. 从 alpha 生成剪影轮廓（OpenCV `findContours` + `approxPolyDP`，本脚本的做法）；
3. 把文件放进 `assets/chars/`，在 `assets/chars.js` 里补一条 `{ file, w, h, d }`；
4. 在 `data.js` 里补一条记录，并给一个舞台槽位 `{ cx, h, z }`。

> 追求视觉质量时，**槽位最好手排**：谁站哪、谁在前、朝左还是朝右、身体怎么叠，都写进 `slot`。全自动布局很难做出「看起来在互动」的效果。
>
> 角色剪影只取外轮廓（不含身体内部的镂空），所以手臂和身体之间的空隙仍然可点；真实项目里如果需要更严格的命中，可以把内轮廓也作为 `clipPath` 的 hole 输出。

## 说明

- 观影记录、日期、评分均为虚构，仅用于演示数据驱动。
- 人物插画为 AI 生成，仅作前端技术演示。
- 页面无外部字体、框架或 CDN 依赖，离线可用。

## 沉淀：最低成本复用这套工作流

如果以后还想做「人物汇集 / 收藏墙 / 长卷」类页面，这套骨架可以几乎原样复用。核心只有一句话：

> **美术资产、舞台布局、交互渲染分开。一个角色只需要一张透明图和三个数 `{ cx, h, z }`，其余全部推导。**

### 最快接入顺序

1. 先只做**剪影占位图**（纯色人形 PNG 也行），把舞台、槽位、增量动效跑通；
2. 槽位调顺了再出正式插画，不要让「等美术」阻塞交互；
3. 正式图按统一风格模板批量生成，统一抠图，批量写进 `assets/chars.js`；
4. 最后才接观影记录、弹层、持久化这些业务。

最费时间的从来不是前端，而是「风格统一 + 抠图 + 槽位」。所以先把便宜的占位方案跑通，是最低成本的路径。

### 数据模型：只需要三个数

```js
// 一个角色的全部舞台信息
{
  id: "nezha",
  name: "哪吒",
  work: "哪吒之魔童闹海",
  year: 2025,
  rating: 9.4,
  accent: "#d24a2e",
  slot: { cx: 300, h: 560, z: 30 }
}

// 对应资产由 assets/chars.js 提供
{ file: "assets/chars/nezha.webp", w: 760, h: 840, d: "M248 13 … Z" }
```

推导只有四行：

```js
const scale = slot.h / asset.h;          // 按高度缩放，宽度自动等比
const w = asset.w * scale;
const left = slot.cx - w / 2;            // cx 是包围盒水平中心，不是左上角
const top = BASELINE - slot.h;           // 所有人都站在同一条 baseline 上
```

`cx` 管横向站位，`h` 管人物大小，`z` 管前后遮挡。**底边中心对齐**比 top 对齐好用得多，天然就是「一排人站在舞台上」的感觉。

### 两个关键结构：三层包装 + 剪影命中

角色的 SVG 建议固定成三层，不要省：

```html
<g class="char" data-z="30" transform="translate(left, top) scale(scale)">
  <g class="char-move">        <!-- 入场：translateY + opacity -->
    <g class="char-art">       <!-- 悬停：scale + drop-shadow -->
      <g class="char-clip" clip-path="url(#clip-nezha)">
        <image href="assets/chars/nezha.webp" width="760" height="840" />
      </g>
    </g>
  </g>
</g>
```

- `char-move` 只负责入场动画；
- `char-art` 只负责 hover 缩放和光晕；
- `char-clip` 只负责剪影，不参与变换。

**不要把入场动画和 hover 变换放在同一个元素上**：WAAPI 的 `fill: both` 或动画结束状态很容易覆盖 CSS hover 的 `transform`，表现为「悬停没反应」。分层之后，动画、交互、命中互不打架。

剪影 path 从 alpha 通道来：

```html
<clipPath id="clip-nezha" clipPathUnits="userSpaceOnUse">
  <path d="M248 13 229 34 233 51 … Z" />
</clipPath>
```

几个硬经验：

- path 的 `M` 后面必须有空格或逗号：`M248 13` 合法，`M248L13` 不合法；之后每对坐标是隐式 lineto，不需要逐点写 `L`；
- 只取外轮廓（`RETR_EXTERNAL`）就足够做点击；身体内部的镂空想精确排除，再加内轮廓并给 `clip-rule="evenodd"`；
- 用 `<img>` 做分层时，透明 PNG **仍然是一个矩形命中区**，会挡住邻居伸过来的手；要么套 SVG `clipPath`，要么用归一化坐标的 `clip-path: url(#…)`；
- CSS `mask` 不改变 hit-testing，`clip-path` 才会。这是选择 clip 而不是 mask 的关键原因。

### 出图模板：一句风格前缀 + 一句角色描述

低成本保持一致性的办法不是换模型，而是固定模板。把下面这段存成模板，只替换角色描述和强调色：

```text
Vintage 1970s cinematic poster character illustration.
Flat cel-shaded vector look with bold black ink outlines, angular shading,
subtle worn print grain. Limited palette anchored in deep navy, warm cream
and golden yellow, with <ACCENT> accents.
Full-body character, entire figure visible from head to toe, centered,
vertical composition, generous empty margin around the figure.
Plain solid chroma green background (#00FF00) with light paper texture,
no floor, no ground shadow, no text, no border, no logo, no other characters.
Single original stylized character illustration.
```

角色描述尽量写「视觉特征」而不是作品名 / 真人名，例如：

> a young wizard schoolboy with messy dark hair, round spectacles, a lightning-shaped scar, black school robe, red-and-gold striped scarf, holding a wooden wand

而不是「Harry Potter」或「某演员」。这样更容易通过内容审核，也更方便做成不涉及肖像权的原创插画。

出图时盯住三件事：

1. **全身完整**：头到脚都在画面里，脚下留白，避免裁掉鞋子；
2. **背景纯色**：允许轻微纸张纹理，但不要地面、投影、渐变、文字；
3. **风格一致**：同一套描边、光照方向、视角、色板。换角色不改模板，只改描述和 accent。

如果人物本身有大量绿色（绿袍、绿发），把绿幕换成洋红或蓝幕，或者直接走 `rembg` / BiRefNet 抠图，不要硬键。

### 抠图与轮廓：几个省事的默认值

`scripts/process.py` 里的经验参数：

- 背景色不取固定值，取图片**边框像素的中位数**，生成模型的绿幕很少是纯 `#00FF00`；
- 用 `G - max(R, B)`（绿色优势）算 alpha，比 RGB 距离更抗纹理和阴影；
- 半透明边缘做颜色反解（unmix）再做 despill，否则深色背景上会有绿边；
- 缩放时用**预乘 alpha**，避免透明像素的绿色被插值到边缘；
- 小连通域直接删，抠图噪点不值得留；
- 输出高度 840px、WebP q92，单张约 80–130KB，9 张不到 1MB，非常适合这种页面。

批量流程就一条命令：

```bash
python scripts/process.py
```

### 排版：槽位手排，别相信自动布局

这套效果好不好看，80% 取决于槽位。建议：

- baseline 固定，人物高度在 500–600 之间波动，别全部一样高；
- 相邻 `cx` 间距约 200–240，正好让衣摆、披风、武器自然叠一点；
- `z` 不要单调递增，交替前后才有「人群」感，例如 `[30, 45, 25, 50, 35, 20, 55, 40, 30]`；
- 脸与脸之间至少留 150 左右横向距离，避免关键五官被挡；
- 宽道具角色（披风、长枪、翅膀）左右各多留 40–60；
- 阴影用统一 baseline 上的椭圆 + blur，放在所有角色下面，不要每个角色自己画地面。

移动端不要求整条长卷塞进屏幕：保持可横向滚动，并在底部给一句「横向拖动查看整条长卷」的提示，比把人物缩成蚂蚁更合理。

### 增量演出：六件套

真正让人觉得「在生长」的不是入场动画本身，而是同时发生的反馈：

1. **入场**：从下方 80–100px 升起 + 轻微回弹 + 淡入，约 800ms；
2. **NEW 星标**：12 角星 burst + `NEW` 文字，下一次添加时替换掉旧的；
3. **聚光灯**：给舞台加 `spotlight` class，其他角色降到 0.4，新角色保持 1，1.2s 后恢复；
4. **进度反馈**：数字 bump、pips 点亮、按钮文案变化；
5. **长卷生长**：按已用槽位重算 viewBox 和 svg 宽度，`requestAnimationFrame` 后平滑滚到最右；
6. **闪光**：舞台叠加一次径向高光，0.6s 消失。

注意两个 class 的优先级：`has-hover` 的变暗和 `spotlight` 的变暗可能同时存在，写 CSS 时让 `is-new` 的 `opacity: 1` 放在最后，避免新角色被误伤。

顺手加一个降级：

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
```

### 接业务时的最小改动

这个 demo 只保留了前端内存状态，接真实“观影记录”时建议这样拆：

- `data.js` / 后端表只存**作品元数据**：id、作品名、年份、评分、观看日期、短评、角色 id；
- 舞台坐标存在**独立的布局表**里：`recordId → { cx, h, z }`，不要和作品数据混在一起；
- 页面启动时先拿「已入卷的 id 列表」，再按顺序渲染；`current = ids.length`；
- 新增记录时只 append 新节点并触发增量动效，不要整页重渲染；
- 删除 / 排序时改数组后整体重渲染，并跳过入场动画；
- 本地先接 `localStorage`（存 id 列表和版本号）就能当个人工具用，后面换 DB 只改一层数据源。

原则：**渲染层只认“id + 槽位 + 资产 manifest”**，不认数据库结构；这样持久化方案随时能换。

### 验收与调试：别靠肉眼猜

- 用 Playwright + 系统 Edge 跑桌面和手机两个视口，截图检查构图；
- 控制台必须没有 `<path> attribute d: Expected number`，这类错误通常就是 path 分隔符问题；
- 验证「透明区域不抢点击」：用 `document.elementFromPoint(x, y)` 查命中的元素，或者直接点击人物躯干而不是 bbox 中心；
- **不要用 `locator.hover()` 直接悬停 SVG 角色**：Playwright 默认点 bbox 中心，而人形 bbox 中心很可能是透明的，会报「被 svg 拦截」。改用 `page.mouse.move()` 到头部/躯干坐标；
- 每次改动至少验证：加人、悬停提层、点击开票、Esc 关闭、一键铺满、重置、移动端横向滚动。

### 什么时候该换方案

- **1–3 个角色**：绝对定位 `<img>` + 少量 JS 就够，不必上这套；
- **10–30 个角色**：当前 SVG + clipPath 方案非常舒服，单页无压力；
- **50+ 个角色 / 大量特效**：考虑 Canvas / PixiJS / Konva，命中测试用离屏颜色图或路径测试；DOM/SVG 仍能做，但要开始做可视区域懒加载和分层渲染；
- **只是固定海报热区**：`<map><area>` 仍然能用，但它不适合增量、动态重排和 hover 提层，别拿它做收藏墙。

### 复用清单

拷走这些文件：

```text
index.html
styles.css
app.js
data.js
assets/chars.js
assets/chars/*.webp
scripts/process.py
```

替换：

```text
1. data.js 里的记录、作品元数据、slot
2. assets/raw/*.png（或直接准备透明 WebP）
3. styles.css 里的 :root 色板和 h1 文案
4. 跑 python scripts/process.py 重新生成 chars.js
```

保留：

```text
- viewBox + baseline 坐标系
- 三层 char 包装
- clipPath 剪影命中
- z 序 + 悬停 appendChild
- 增量六件套
```

按这个顺序做，通常一个下午就能从「只有几个角色图」到「可交互、可增量、手机也能看」的成品。
