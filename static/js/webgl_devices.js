let devicesState = { active_device_id: '', latest_fw_version: '1.0.0', connected_count: 0, devices: [], available_models: [] };
let firmwareTargetDeviceId = '';
const _stlMeshCache = new Map();
const _deckTexImgCache = new Map();
const _activeDevice3DViewers = [];
const _escDevHtml = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function _appendBox(p, n, x0, y0, z0, x1, y1, z1) {
    const faces = [
        [[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1],[0,0,1]],
        [[x1,y0,z0],[x0,y0,z0],[x0,y1,z0],[x1,y1,z0],[0,0,-1]],
        [[x0,y1,z1],[x1,y1,z1],[x1,y1,z0],[x0,y1,z0],[0,1,0]],
        [[x0,y0,z0],[x1,y0,z0],[x1,y0,z1],[x0,y0,z1],[0,-1,0]],
        [[x1,y0,z1],[x1,y0,z0],[x1,y1,z0],[x1,y1,z1],[1,0,0]],
        [[x0,y0,z0],[x0,y0,z1],[x0,y1,z1],[x0,y1,z0],[-1,0,0]],
    ];
    for (const [a, b, c, d, nm] of faces) {
        for (const tri of [[a, b, c], [a, c, d]]) {
            for (const pt of tri) {
                p.push(pt[0], pt[1], pt[2]);
                n.push(nm[0], nm[1], nm[2]);
            }
        }
    }
}

function _buildInternalHardwareGroups(modelId, connected) {
    const isRp = String(modelId || '').includes('rp2040');
    const p = [], n = [];
    const groups = [];
    const addGroup = (color, glow, fn) => {
        const start = p.length / 3;
        fn();
        groups.push({ start, count: (p.length / 3) - start, color, glow });
    };
    addGroup(isRp ? [0.10, 0.24, 0.42] : [0.08, 0.34, 0.22], [0, 0, 0], () => {
        _appendBox(p, n, -0.34, -0.21, -0.145, 0.34, 0.16, -0.105);
    });
    addGroup([0.62, 0.65, 0.70], [0.06, 0.06, 0.08], () => {
        _appendBox(p, n, -0.11, -0.02, -0.172, 0.11, 0.13, -0.145);
        _appendBox(p, n, -0.065, -0.255, -0.205, 0.065, -0.165, -0.115);
    });
    addGroup([0.14, 0.15, 0.17], [0, 0, 0], () => {
        _appendBox(p, n, -0.27, 0.02, -0.162, -0.15, 0.12, -0.145);
        _appendBox(p, n, 0.15, -0.10, -0.162, 0.28, 0.02, -0.145);
    });
    addGroup(
        connected ? [0.16, 0.92, 0.46] : [0.22, 0.22, 0.24],
        connected ? [0.10, 0.75, 0.32] : [0, 0, 0],
        () => { _appendBox(p, n, 0.15, 0.06, -0.168, 0.20, 0.105, -0.145); }
    );
    return { pos: new Float32Array(p), norm: new Float32Array(n), groups };
}

function _computeScreenQuad(pos, norm, triCount) {
    const clusters = new Map();
    for (let t = 0; t < triCount; t++) {
        const b = t * 9;
        const nx = norm[b], ny = norm[b + 1], nz = norm[b + 2];
        if (Math.abs(nx) < 0.08 && ny > 0.2 && nz > 0.2) {
            const d = ny * pos[b + 1] + nz * pos[b + 2];
            const key = Math.round(d * 20);
            let arr = clusters.get(key);
            if (!arr) { arr = []; clusters.set(key, arr); }
            arr.push(t);
        }
    }
    let best = null;
    for (const arr of clusters.values()) {
        if (!best || arr.length > best.length) best = arr;
    }
    if (!best || best.length < 2) return null;

    let sumNy = 0, sumNz = 0;
    for (const t of best) {
        sumNy += norm[t * 9 + 1];
        sumNz += norm[t * 9 + 2];
    }
    const nl = Math.hypot(sumNy, sumNz) || 1;
    const ny = sumNy / nl, nz = sumNz / nl;
    const uy = nz, uz = -ny;

    let minX = Infinity, maxX = -Infinity, minV = Infinity, maxV = -Infinity, sumD = 0, cnt = 0;
    for (const t of best) {
        const b = t * 9;
        for (let k = 0; k < 3; k++) {
            const x = pos[b + k * 3], y = pos[b + k * 3 + 1], z = pos[b + k * 3 + 2];
            const v = y * uy + z * uz;
            const d = y * ny + z * nz;
            if (x < minX) minX = x; if (x > maxX) maxX = x;
            if (v < minV) minV = v; if (v > maxV) maxV = v;
            sumD += d; cnt++;
        }
    }
    const dScreen = (sumD / Math.max(1, cnt)) + 0.005;
    const padX = (maxX - minX) * 0.13;
    const padV = (maxV - minV) * 0.14;
    const x0 = minX + padX, x1 = maxX - padX;
    const v0 = minV + padV, v1 = maxV - padV;
    const pt = (x, v) => [x, dScreen * ny + v * uy, dScreen * nz + v * uz];
    const bl = pt(x0, v0), br = pt(x1, v0), tr = pt(x1, v1), tl = pt(x0, v1);
    return {
        pos: new Float32Array([
            bl[0], bl[1], bl[2], br[0], br[1], br[2], tr[0], tr[1], tr[2],
            bl[0], bl[1], bl[2], tr[0], tr[1], tr[2], tl[0], tl[1], tl[2]
        ]),
        uv: new Float32Array([
            0, 1, 1, 1, 1, 0,
            0, 1, 1, 0, 0, 0
        ])
    };
}

function _getCachedTexImage(src, onLoad) {
    if (!src) return null;
    const existing = _deckTexImgCache.get(src);
    if (existing) {
        if (existing.complete && existing.naturalWidth > 0) return existing;
        if (onLoad && !existing._failed) existing.addEventListener('load', onLoad, { once: true });
        return null;
    }
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img._failed = false;
    img.onload = () => { if (onLoad) onLoad(); };
    img.onerror = () => { img._failed = true; };
    img.src = src;
    _deckTexImgCache.set(src, img);
    return null;
}

function _roundRectPath(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
}

function renderLiveDeckScreenCanvas(device, targetCanvas, onAssetLoaded) {
    const W = 480, H = 320;
    if (targetCanvas.width !== W) targetCanvas.width = W;
    if (targetCanvas.height !== H) targetCanvas.height = H;
    const ctx = targetCanvas.getContext('2d');
    if (!ctx) return;

    const t = THEMES[(appSettings && appSettings.theme) || 'espresso'] || THEMES.espresso;
    ctx.fillStyle = t.bg || '#120c09';
    ctx.fillRect(0, 0, W, H);

    const deckWp = (device && !device.is_active)
        ? String(device.deck_wallpaper || '')
        : ((appSettings && appSettings.deck_wallpaper) ? String(appSettings.deck_wallpaper) : '');
    if (deckWp && !deckWp.startsWith('preset:')) {
        const wpImg = _getCachedTexImage(deckWp, onAssetLoaded);
        if (wpImg) {
            const scale = Math.max(W / wpImg.naturalWidth, H / wpImg.naturalHeight);
            const dw = wpImg.naturalWidth * scale, dh = wpImg.naturalHeight * scale;
            ctx.drawImage(wpImg, (W - dw) / 2, (H - dh) / 2, dw, dh);
        }
    } else if (deckWp && deckWp.startsWith('preset:')) {
        const g = ctx.createLinearGradient(0, 0, W, H);
        g.addColorStop(0, t.panel || '#1b120d');
        g.addColorStop(0.5, t.accent || '#d92020');
        g.addColorStop(1, t.bg || '#120c09');
        ctx.globalAlpha = 0.42;
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, W, H);
        ctx.globalAlpha = 1;
    }

    const layout = (device && device.is_active)
        ? (currentLayout || {})
        : ((device && device.preview_slots) || {});
    const rawOp = (device && !device.is_active && device.button_opacity !== undefined && device.button_opacity !== null)
        ? Number(device.button_opacity)
        : ((appSettings && appSettings.button_opacity !== undefined && appSettings.button_opacity !== null)
            ? Number(appSettings.button_opacity)
            : 100);
    const btnAlpha = Math.max(0.08, Math.min(1, rawOp / 100));

    const gCols = Math.max(2, Math.min(6, Number((device && !device.is_active ? device.grid_cols : appSettings.grid_cols) || 5)));
    const gRows = Math.max(2, Math.min(4, Number((device && !device.is_active ? device.grid_rows : appSettings.grid_rows) || 3)));
    const gTotal = gCols * gRows;
    const padX = 10, padY = 10, gapX = 8, gapY = 8;
    const tileW = Math.floor((W - padX * 2 - gapX * (gCols - 1)) / gCols);
    const tileH = Math.floor((H - padY * 2 - gapY * (gRows - 1)) / gRows);
    const covered = new Set();

    for (let i = 1; i <= gTotal; i++) {
        if (covered.has(i)) continue;
        const col = (i - 1) % gCols;
        const row = Math.floor((i - 1) / gCols);
        const cmd = layout[String(i)];
        const maxSpan = gCols - col;
        const rawSpan = cmd && cmd.action ? Number(cmd.col_span || 1) : 1;
        const span = Math.max(1, Math.min(maxSpan, Number.isFinite(rawSpan) ? Math.floor(rawSpan) : 1));
        for (let k = 1; k < span; k++) covered.add(i + k);

        const x = padX + col * (tileW + gapX);
        const y = padY + row * (tileH + gapY);
        const w = tileW * span + gapX * (span - 1);
        const h = tileH;

        ctx.save();
        _roundRectPath(ctx, x, y, w, h, 10);
        if (cmd && cmd.action) {
            ctx.globalAlpha = btnAlpha;
            ctx.fillStyle = (cmd.color && cmd.color.startsWith('#')) ? cmd.color : (t.surface || '#251a13');
            ctx.fill();
            ctx.globalAlpha = 1;
            ctx.strokeStyle = t.border || '#36251b';
            ctx.lineWidth = 1.5;
            ctx.stroke();

            ctx.clip();
            const imgSrc = cmd.image || cmd.bg_image || '';
            const isTouchbar = span > 1;
            if (imgSrc) {
                const img = _getCachedTexImage(imgSrc, onAssetLoaded);
                if (img) {
                    if (isTouchbar) {
                        ctx.drawImage(img, x, y, w, h);
                    } else {
                        const hasLbl = Boolean(String(cmd.label || '').trim());
                        const maxSz = hasLbl ? 44 : 54;
                        const sc = Math.min(maxSz / img.naturalWidth, maxSz / img.naturalHeight);
                        const iw = img.naturalWidth * sc, ih = img.naturalHeight * sc;
                        ctx.drawImage(img, x + (w - iw) / 2, y + (hasLbl ? 12 : (h - ih) / 2), iw, ih);
                    }
                }
            }
            const lbl = String(cmd.label || '').trim();
            if (lbl && !isTouchbar) {
                ctx.fillStyle = t.text || '#f3e5d8';
                ctx.font = '600 12px "Segoe UI", sans-serif';
                ctx.textAlign = 'center';
                ctx.textBaseline = 'bottom';
                const shortLbl = lbl.length > 11 ? lbl.slice(0, 10) + '…' : lbl;
                ctx.fillText(shortLbl, x + w / 2, y + h - 8);
            }
        } else {
            ctx.globalAlpha = 0.28;
            ctx.strokeStyle = t.muted || '#8c7362';
            ctx.setLineDash([4, 4]);
            ctx.lineWidth = 1.2;
            ctx.stroke();
        }
        ctx.restore();
    }

    const sheen = ctx.createLinearGradient(0, 0, W * 0.75, H * 0.85);
    sheen.addColorStop(0, 'rgba(255,255,255,0.10)');
    sheen.addColorStop(0.45, 'rgba(255,255,255,0.02)');
    sheen.addColorStop(1, 'rgba(0,0,0,0.08)');
    ctx.fillStyle = sheen;
    ctx.fillRect(0, 0, W, H);
}

function disposeAllDevice3DViewers() {
    while (_activeDevice3DViewers.length > 0) {
        const v = _activeDevice3DViewers.pop();
        try {
            if (v && v.dispose) v.dispose();
        } catch {}
    }
}

function refreshAllDevice3DScreens() {
    for (let i = _activeDevice3DViewers.length - 1; i >= 0; i--) {
        const v = _activeDevice3DViewers[i];
        if (!v || !v.canvas || !v.canvas.isConnected) {
            try { if (v && v.dispose) v.dispose(); } catch {}
            _activeDevice3DViewers.splice(i, 1);
            continue;
        }
        v.refreshScreen();
    }
}

function parseStlBuffer(buf) {
    const dv = new DataView(buf);
    const isBinary = buf.byteLength >= 84 && (84 + dv.getUint32(80, true) * 50 === buf.byteLength);
    const rawVerts = [];
    if (isBinary) {
        const count = dv.getUint32(80, true);
        for (let i = 0; i < count; i++) {
            const off = 84 + i * 50;
            for (let k = 0; k < 3; k++) {
                const vo = off + 12 + k * 12;
                rawVerts.push(dv.getFloat32(vo, true), dv.getFloat32(vo + 4, true), dv.getFloat32(vo + 8, true));
            }
        }
    } else {
        const txt = new TextDecoder().decode(buf);
        const re = /vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)/g;
        let m;
        while ((m = re.exec(txt)) !== null) {
            rawVerts.push(parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]));
        }
    }
    const triCount = Math.floor(rawVerts.length / 9);
    if (!triCount) return null;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
    for (let i = 0; i < triCount * 9; i += 3) {
        const x = rawVerts[i], y = rawVerts[i + 1], z = rawVerts[i + 2];
        if (x < minX) minX = x; if (x > maxX) maxX = x;
        if (y < minY) minY = y; if (y > maxY) maxY = y;
        if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
    }
    const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2, cz = (minZ + maxZ) / 2;
    const scale = Math.max(maxX - minX, maxY - minY, maxZ - minZ) || 1;
    const pos = new Float32Array(triCount * 9);
    const norm = new Float32Array(triCount * 9);
    for (let t = 0; t < triCount; t++) {
        const b = t * 9;
        const ax = (rawVerts[b] - cx) / scale, ay = (rawVerts[b + 1] - cy) / scale, az = (rawVerts[b + 2] - cz) / scale;
        const bx = (rawVerts[b + 3] - cx) / scale, by = (rawVerts[b + 4] - cy) / scale, bz = (rawVerts[b + 5] - cz) / scale;
        const cx2 = (rawVerts[b + 6] - cx) / scale, cy2 = (rawVerts[b + 7] - cy) / scale, cz2 = (rawVerts[b + 8] - cz) / scale;
        pos[b] = ax; pos[b + 1] = ay; pos[b + 2] = az;
        pos[b + 3] = bx; pos[b + 4] = by; pos[b + 5] = bz;
        pos[b + 6] = cx2; pos[b + 7] = cy2; pos[b + 8] = cz2;
        const ux = bx - ax, uy = by - ay, uz = bz - az;
        const vx = cx2 - ax, vy = cy2 - ay, vz = cz2 - az;
        let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        const nl = Math.hypot(nx, ny, nz) || 1;
        nx /= nl; ny /= nl; nz /= nl;
        for (let k = 0; k < 3; k++) {
            norm[b + k * 3] = nx; norm[b + k * 3 + 1] = ny; norm[b + k * 3 + 2] = nz;
        }
    }
    return { pos, norm, count: triCount * 3, screenQuad: _computeScreenQuad(pos, norm, triCount) };
}

async function loadStlMesh(url) {
    if (!url || !url.toLowerCase().endsWith('.stl')) return null;
    if (_stlMeshCache.has(url)) return _stlMeshCache.get(url);
    try {
        const res = await fetch(url);
        if (!res.ok) { _stlMeshCache.set(url, null); return null; }
        const mesh = parseStlBuffer(await res.arrayBuffer());
        _stlMeshCache.set(url, mesh);
        return mesh;
    } catch {
        _stlMeshCache.set(url, null);
        return null;
    }
}

function buildFallbackBuffers() {
    const p = [], n = [];
    const pushQuad = (a, b, c, d) => {
        const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
        const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
        let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        const nl = Math.hypot(nx, ny, nz) || 1;
        nx /= nl; ny /= nl; nz /= nl;
        for (const tri of [[a, b, c], [a, c, d]]) {
            for (const pt of tri) { p.push(pt[0], pt[1], pt[2]); n.push(nx, ny, nz); }
        }
    };
    const W = 0.46, H = 0.30, D_bot = 0.22, D_top = 0.08, tilt = 0.12;
    const flb = [-W, -H * 0.55, D_bot], frb = [W, -H * 0.55, D_bot];
    const flt = [-W, H * 0.55, D_bot - tilt], frt = [W, H * 0.55, D_bot - tilt];
    const blb = [-W, -H * 0.55, -D_bot], brb = [W, -H * 0.55, -D_bot];
    const blt = [-W, H * 0.55, -D_top], brt = [W, H * 0.55, -D_top];
    pushQuad(flb, frb, frt, flt);
    pushQuad(brb, blb, blt, brt);
    pushQuad(flt, frt, brt, blt);
    pushQuad(blb, flb, flt, blt);
    pushQuad(frb, brb, brt, frt);
    pushQuad(blb, brb, frb, flb);
    const posArr = new Float32Array(p);
    const normArr = new Float32Array(n);
    return { pos: posArr, norm: normArr, count: p.length / 3, screenQuad: _computeScreenQuad(posArr, normArr, p.length / 9) };
}
const _FALLBACK_GL_MESH = buildFallbackBuffers();

function mountDevice3DCanvas(canvas, device) {
    if (!canvas || !canvas.isConnected) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const W = canvas.clientWidth || 290;
    const H = canvas.clientHeight || 164;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);

    const gl = canvas.getContext('webgl', { antialias: true, alpha: true, preserveDrawingBuffer: false });
    if (!gl) return;

    const vsSrc = `
        attribute vec3 aPos;
        attribute vec3 aNorm;
        uniform mat4 uMvp;
        uniform mat3 uNormMat;
        varying vec3 vN;
        varying vec3 vPos;
        void main() {
            vN = normalize(uNormMat * aNorm);
            vPos = aPos;
            gl_Position = uMvp * vec4(aPos, 1.0);
        }
    `;
    const fsSrc = `
        precision mediump float;
        varying vec3 vN;
        varying vec3 vPos;
        uniform vec3 uBaseCol;
        uniform vec3 uAccent;
        void main() {
            vec3 N = normalize(vN);
            vec3 L1 = normalize(vec3(0.45, 0.78, 0.65));
            vec3 L2 = normalize(vec3(-0.6, 0.25, -0.5));
            float d1 = abs(dot(N, L1));
            float d2 = abs(dot(N, L2)) * 0.35;
            float rim = pow(1.0 - abs(N.z), 2.5) * 0.28;
            vec3 col = uBaseCol * (0.28 + d1 * 0.68 + d2) + uAccent * rim;
            gl_FragColor = vec4(col, 1.0);
        }
    `;
    const compile = (type, src) => {
        const s = gl.createShader(type);
        gl.shaderSource(s, src);
        gl.compileShader(s);
        return s;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, vsSrc));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fsSrc));
    gl.linkProgram(prog);
    gl.useProgram(prog);

    const screenVsSrc = `
        attribute vec3 aPos;
        attribute vec2 aUv;
        uniform mat4 uMvp;
        varying vec2 vUv;
        void main() {
            vUv = aUv;
            gl_Position = uMvp * vec4(aPos, 1.0);
        }
    `;
    const screenFsSrc = `
        precision mediump float;
        varying vec2 vUv;
        uniform sampler2D uTex;
        uniform float uDim;
        void main() {
            vec4 c = texture2D(uTex, vUv);
            gl_FragColor = vec4(c.rgb * uDim, 1.0);
        }
    `;
    const screenProg = gl.createProgram();
    gl.attachShader(screenProg, compile(gl.VERTEX_SHADER, screenVsSrc));
    gl.attachShader(screenProg, compile(gl.FRAGMENT_SHADER, screenFsSrc));
    gl.linkProgram(screenProg);

    const sPosBuf = gl.createBuffer();
    const sUvBuf = gl.createBuffer();
    const sAPos = gl.getAttribLocation(screenProg, 'aPos');
    const sAUv = gl.getAttribLocation(screenProg, 'aUv');
    const sUMvp = gl.getUniformLocation(screenProg, 'uMvp');
    const sUTex = gl.getUniformLocation(screenProg, 'uTex');
    const sUDim = gl.getUniformLocation(screenProg, 'uDim');

    const screenTex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, screenTex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);

    const screenCanvas = document.createElement('canvas');
    let hasScreenQuad = false;

    const posBuf = gl.createBuffer();
    const normBuf = gl.createBuffer();
    const hwPosBuf = gl.createBuffer();
    const hwNormBuf = gl.createBuffer();
    const hwMesh = _buildInternalHardwareGroups(device.model, device.connected);
    gl.bindBuffer(gl.ARRAY_BUFFER, hwPosBuf);
    gl.bufferData(gl.ARRAY_BUFFER, hwMesh.pos, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, hwNormBuf);
    gl.bufferData(gl.ARRAY_BUFFER, hwMesh.norm, gl.STATIC_DRAW);
    const aPos = gl.getAttribLocation(prog, 'aPos');
    const aNorm = gl.getAttribLocation(prog, 'aNorm');
    const uMvp = gl.getUniformLocation(prog, 'uMvp');
    const uNormMat = gl.getUniformLocation(prog, 'uNormMat');
    const uBaseCol = gl.getUniformLocation(prog, 'uBaseCol');
    const uAccent = gl.getUniformLocation(prog, 'uAccent');

    let vertCount = 0;
    const uploadMesh = (m) => {
        if (!m || !m.count) return;
        gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
        gl.bufferData(gl.ARRAY_BUFFER, m.pos, gl.STATIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER, normBuf);
        gl.bufferData(gl.ARRAY_BUFFER, m.norm, gl.STATIC_DRAW);
        vertCount = m.count;
        if (m.screenQuad) {
            gl.bindBuffer(gl.ARRAY_BUFFER, sPosBuf);
            gl.bufferData(gl.ARRAY_BUFFER, m.screenQuad.pos, gl.STATIC_DRAW);
            gl.bindBuffer(gl.ARRAY_BUFFER, sUvBuf);
            gl.bufferData(gl.ARRAY_BUFFER, m.screenQuad.uv, gl.STATIC_DRAW);
            hasScreenQuad = true;
        } else {
            hasScreenQuad = false;
        }
    };
    uploadMesh(_FALLBACK_GL_MESH);

    let screenRefreshPending = false;
    const uploadScreenTexture = () => {
        renderLiveDeckScreenCanvas(device, screenCanvas, () => {
            if (!screenRefreshPending && canvas.isConnected) {
                screenRefreshPending = true;
                requestAnimationFrame(() => {
                    screenRefreshPending = false;
                    uploadScreenTexture();
                    render();
                });
            }
        });
        gl.bindTexture(gl.TEXTURE_2D, screenTex);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, screenCanvas);
    };
    uploadScreenTexture();

    let yaw = -0.42, pitch = 0.28;
    let dragging = false, lastX = 0, lastY = 0;

    const hexToRgb01 = (hex) => {
        const h = (hex || '#d92020').replace('#', '').trim();
        if (h.length !== 6) return [0.85, 0.13, 0.13];
        return [parseInt(h.slice(0, 2), 16) / 255, parseInt(h.slice(2, 4), 16) / 255, parseInt(h.slice(4, 6), 16) / 255];
    };
    const accRgb = hexToRgb01(getComputedStyle(document.documentElement).getPropertyValue('--accent').trim());

    function render() {
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.enable(gl.DEPTH_TEST);
        gl.depthFunc(gl.LEQUAL);

        const aspect = canvas.width / Math.max(1, canvas.height);
        const fov = 34 * Math.PI / 180;
        const f = 1.0 / Math.tan(fov / 2);
        const near = 0.1, far = 20.0;
        const cy = Math.cos(yaw), sy = Math.sin(yaw);
        const cp = Math.cos(pitch), sp = Math.sin(pitch);
        const dist = 2.05;

        const r00 = cy,      r01 = 0,   r02 = sy;
        const r10 = sp * sy, r11 = cp,  r12 = -sp * cy;
        const r20 = -cp * sy, r21 = sp, r22 = cp * cy;

        const px = f / aspect, py = f;
        const pz = (far + near) / (near - far), pw = (2 * far * near) / (near - far);

        const mvp = new Float32Array([
            px * r00, py * r10, pz * r20, -r20,
            px * r01, py * r11, pz * r21, -r21,
            px * r02, py * r12, pz * r22, -r22,
            0,        0,        pz * (-dist) + pw, dist
        ]);
        const nmat = new Float32Array([
            r00, r10, r20,
            r01, r11, r21,
            r02, r12, r22
        ]);

        gl.useProgram(prog);
        gl.uniformMatrix4fv(uMvp, false, mvp);
        gl.uniformMatrix3fv(uNormMat, false, nmat);
        gl.uniform3f(uBaseCol, 0.30, 0.31, 0.34);
        gl.uniform3f(uAccent, device.connected ? accRgb[0] * 0.55 : 0.25, device.connected ? accRgb[1] * 0.55 : 0.28, device.connected ? accRgb[2] * 0.55 : 0.35);

        gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
        gl.enableVertexAttribArray(aPos);
        gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);

        gl.bindBuffer(gl.ARRAY_BUFFER, normBuf);
        gl.enableVertexAttribArray(aNorm);
        gl.vertexAttribPointer(aNorm, 3, gl.FLOAT, false, 0, 0);

        gl.drawArrays(gl.TRIANGLES, 0, vertCount);

        gl.bindBuffer(gl.ARRAY_BUFFER, hwPosBuf);
        gl.enableVertexAttribArray(aPos);
        gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, hwNormBuf);
        gl.enableVertexAttribArray(aNorm);
        gl.vertexAttribPointer(aNorm, 3, gl.FLOAT, false, 0, 0);
        for (const g of hwMesh.groups) {
            gl.uniform3f(uBaseCol, g.color[0], g.color[1], g.color[2]);
            gl.uniform3f(uAccent, g.glow[0], g.glow[1], g.glow[2]);
            gl.drawArrays(gl.TRIANGLES, g.start, g.count);
        }

        if (hasScreenQuad) {
            gl.enable(gl.CULL_FACE);
            gl.cullFace(gl.BACK);
            gl.useProgram(screenProg);
            gl.uniformMatrix4fv(sUMvp, false, mvp);
            gl.uniform1f(sUDim, device.connected ? 1.0 : 0.58);
            gl.activeTexture(gl.TEXTURE0);
            gl.bindTexture(gl.TEXTURE_2D, screenTex);
            gl.uniform1i(sUTex, 0);

            gl.bindBuffer(gl.ARRAY_BUFFER, sPosBuf);
            gl.enableVertexAttribArray(sAPos);
            gl.vertexAttribPointer(sAPos, 3, gl.FLOAT, false, 0, 0);

            gl.bindBuffer(gl.ARRAY_BUFFER, sUvBuf);
            gl.enableVertexAttribArray(sAUv);
            gl.vertexAttribPointer(sAUv, 2, gl.FLOAT, false, 0, 0);

            gl.drawArrays(gl.TRIANGLES, 0, 6);
            gl.disable(gl.CULL_FACE);
        }
    }

    _activeDevice3DViewers.push({
        canvas,
        refreshScreen: () => { uploadScreenTexture(); render(); },
        dispose: () => {
            const ext = gl.getExtension('WEBGL_lose_context');
            if (ext) ext.loseContext();
        }
    });

    canvas.onpointerdown = (e) => { dragging = true; lastX = e.clientX; lastY = e.clientY; canvas.setPointerCapture(e.pointerId); };
    canvas.onpointermove = (e) => {
        if (!dragging) return;
        yaw += (e.clientX - lastX) * 0.012;
        pitch = Math.max(-1.1, Math.min(1.1, pitch + (e.clientY - lastY) * 0.012));
        lastX = e.clientX; lastY = e.clientY;
        render();
    };
    canvas.onpointerup = () => { dragging = false; };
    render();

    if (device.model_3d_url) {
        loadStlMesh(device.model_3d_url).then(loaded => {
            if (loaded && loaded.count) {
                uploadMesh(loaded);
                render();
            }
        });
    }
}

function updateHeaderDevicePill() {
    const hdrBtn = document.getElementById('header-usb-btn');
    const hdrLbl = document.getElementById('header-usb-label');
    if (!hdrBtn || !hdrLbl) return;
    const n = Number(devicesState.connected_count || 0);
    if (n > 0) {
        hdrBtn.classList.add('connected');
        hdrLbl.textContent = n === 1 ? '1 Device Connected' : `${n} Devices Connected`;
    } else {
        hdrBtn.classList.remove('connected');
        hdrLbl.textContent = 'No Device';
    }
}

function renderDeckDeviceSwitcher() {
    const wrap = document.getElementById('deck-device-switcher-wrap');
    const sel = document.getElementById('deck-device-select');
    if (!wrap || !sel) return;
    const devs = devicesState.devices || [];
    if (devs.length <= 1) {
        wrap.style.display = 'none';
        return;
    }
    wrap.style.display = 'flex';
    sel.innerHTML = '';
    devs.forEach(d => {
        const opt = document.createElement('option');
        opt.value = d.id;
        opt.textContent = `${d.connected ? '● ' : '○ '}${d.name}`;
        if (d.id === devicesState.active_device_id) opt.selected = true;
        sel.appendChild(opt);
    });
}

function renderDevicesGrid() {
    const grid = document.getElementById('devices-grid');
    if (!grid) return;
    disposeAllDevice3DViewers();
    grid.innerHTML = '';
    const devs = devicesState.devices || [];
    devs.forEach(dev => {
        const card = document.createElement('div');
        card.className = 'settings-box';
        card.style.cssText = `margin:0; padding:0; overflow:hidden; display:flex; flex-direction:column; border-color:${dev.is_active ? 'var(--accent)' : 'var(--border)'};`;

        const connBg = dev.connected ? 'rgba(74,222,128,0.16)' : 'rgba(148,163,184,0.14)';
        const connCol = dev.connected ? '#4ade80' : 'var(--muted)';
        const connText = dev.connected ? 'Connected' : 'Disconnected';

        let fwText = 'Offline', fwCol = 'var(--muted)', fwBg = 'rgba(148,163,184,0.12)';
        if (dev.fw_status === 'up_to_date') {
            fwText = `Up to date · v${dev.fw_version}`;
            fwCol = '#4ade80'; fwBg = 'rgba(74,222,128,0.14)';
        } else if (dev.fw_status === 'update_available') {
            fwText = `Update available · v${dev.latest_fw_version}`;
            fwCol = '#fbbf24'; fwBg = 'rgba(251,191,36,0.16)';
        } else if (dev.connected) {
            fwText = 'Firmware ready';
            fwCol = '#38bdf8'; fwBg = 'rgba(56,189,248,0.15)';
        }

        card.innerHTML = `
            <div style="position:relative; height:164px; background:var(--bg); border-bottom:1px solid var(--border);">
                <canvas class="device-3d-canvas" style="width:100%; height:100%; display:block; cursor:grab;" title="Drag to rotate 3D preview"></canvas>
                <span style="position:absolute; top:10px; left:10px; font-size:11px; font-weight:700; padding:3px 9px; border-radius:999px; background:${connBg}; color:${connCol};">${connText}</span>
                ${dev.is_active ? '<span style="position:absolute; top:10px; right:10px; font-size:10px; font-weight:700; padding:3px 8px; border-radius:999px; background:var(--accent); color:#fff;">Active</span>' : ''}
            </div>
            <div style="padding:14px 16px; display:flex; flex-direction:column; gap:10px; flex:1;">
                <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                    <div>
                        <div style="font-size:15px; font-weight:700; color:var(--text);">${_escDevHtml(dev.name)}</div>
                        <div style="font-size:12px; color:var(--muted); margin-top:2px;">${_escDevHtml(dev.model_name)} &middot; ${dev.grid_cols || 5}&times;${dev.grid_rows || 3} &middot; ${dev.profile_count} ${dev.profile_count === 1 ? 'layout' : 'layouts'}</div>
                    </div>
                </div>
                <div>
                    <span style="display:inline-block; font-size:11px; font-weight:600; padding:3px 9px; border-radius:999px; background:${fwBg}; color:${fwCol};">${_escDevHtml(fwText)}</span>
                </div>
                <div style="display:flex; flex-direction:column; gap:7px; margin-top:auto; padding-top:8px; border-top:1px solid var(--border);">
                    <button type="button" class="btn-primary" style="width:100%; padding:8px 10px; font-size:12px;" onclick="configureDevice('${dev.id}')">Configure</button>
                    <div style="display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:6px;">
                        <button type="button" class="btn-accent" style="padding:6px 4px; font-size:11.5px; text-align:center;" onclick="openDeviceFirmware('${dev.id}')">${dev.fw_status === 'update_available' ? 'Update' : 'Firmware'}</button>
                        <button type="button" class="btn-accent" style="padding:6px 4px; font-size:11.5px; text-align:center;" onclick="renameDevicePrompt('${dev.id}')">Rename</button>
                        <button type="button" class="btn-accent" style="padding:6px 4px; font-size:11.5px; text-align:center;" onclick="openDeviceSettingsModal('${dev.id}')">Settings</button>
                    </div>
                </div>
            </div>
        `;
        grid.appendChild(card);
        const canvas = card.querySelector('.device-3d-canvas');
        requestAnimationFrame(() => mountDevice3DCanvas(canvas, dev));
    });
}

function applyDevicesPayload(data) {
    if (!data || !Array.isArray(data.devices)) return;
    devicesState = data;
    updateHeaderDevicePill();
    renderDeckDeviceSwitcher();
    renderDevicesGrid();
    updateConsumerFirmwareView();
}

window.refreshDevicesList = async function() {
    try {
        const r = await fetch('/api/devices');
        if (!r.ok) return;
        applyDevicesPayload(await r.json());
    } catch {}
};

window.selectActiveDevice = async function(deviceId) {
    if (!deviceId) return;
    try {
        const r = await fetch('/api/devices/select', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ device_id: deviceId })
        });
        const d = await r.json();
        if (r.ok) {
            applyDevicesPayload(d);
            const dev = (d.devices || []).find(x => x.id === deviceId);
            if (dev) showToast(`Switched to ${dev.name}`);
        }
    } catch {}
};

window.configureDevice = async function(deviceId) {
    if (deviceId && deviceId !== devicesState.active_device_id) {
        await selectActiveDevice(deviceId);
    }
    switchNavPage('Editor');
};

window.openAddDeviceModal = function() {
    const m = document.getElementById('add-device-modal');
    const inp = document.getElementById('add-dev-name');
    if (inp) inp.value = '';
    if (m) m.style.display = 'flex';
};
window.closeAddDeviceModal = function() {
    const m = document.getElementById('add-device-modal');
    if (m) m.style.display = 'none';
};
let _addDeviceBusy = false;
window.submitAddDevice = async function() {
    if (_addDeviceBusy) return;
    _addDeviceBusy = true;
    const name = (document.getElementById('add-dev-name')?.value || '').trim();
    const model = document.getElementById('add-dev-model')?.value || 'rp2040-zero';
    try {
        const r = await fetch('/api/devices/add', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, model })
        });
        const d = await r.json();
        if (r.ok) {
            applyDevicesPayload(d);
            closeAddDeviceModal();
            showToast('Device added');
        }
    } catch {} finally {
        _addDeviceBusy = false;
    }
};

window.renameDevicePrompt = function(deviceId) {
    const dev = (devicesState.devices || []).find(x => x.id === deviceId);
    if (!dev) return;
    document.getElementById('rename-dev-id').value = dev.id;
    const inp = document.getElementById('rename-dev-name');
    inp.value = dev.name;
    document.getElementById('rename-device-modal').style.display = 'flex';
    requestAnimationFrame(() => { inp.focus(); inp.select(); });
};
window.closeRenameDeviceModal = function() {
    const m = document.getElementById('rename-device-modal');
    if (m) m.style.display = 'none';
};
window.submitRenameDevice = async function() {
    const deviceId = document.getElementById('rename-dev-id').value;
    const next = (document.getElementById('rename-dev-name')?.value || '').trim();
    if (!next) return;
    try {
        const r = await fetch(`/api/devices/${encodeURIComponent(deviceId)}/update`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: next })
        });
        if (r.ok) {
            applyDevicesPayload(await r.json());
            closeRenameDeviceModal();
            showToast(`Renamed to ${next}`);
        }
    } catch {}
};

window.openDeviceSettingsModal = function(deviceId) {
    const dev = (devicesState.devices || []).find(x => x.id === deviceId);
    if (!dev) return;
    document.getElementById('dev-set-id').value = dev.id;
    document.getElementById('dev-set-title').textContent = dev.name;
    document.getElementById('dev-set-sub').textContent = `${dev.model_name} · ${dev.connected ? 'Connected' : 'Disconnected'}`;
    document.getElementById('dev-set-name').value = dev.name;
    document.getElementById('dev-set-model').value = dev.model;
    document.getElementById('dev-set-brightness').value = dev.brightness ?? 100;
    document.getElementById('dev-set-brightness-val').textContent = `${dev.brightness ?? 100}%`;
    document.getElementById('dev-set-rotation').value = String(dev.rotation || 1);
    const gridSel = document.getElementById('dev-set-grid');
    if (gridSel) gridSel.value = `${dev.grid_cols || 5}x${dev.grid_rows || 3}`;
    const connBtn = document.getElementById('dev-set-conn-btn');
    if (connBtn) connBtn.textContent = dev.connected ? 'Disconnect' : 'Connect';
    const delBtn = document.getElementById('dev-set-delete-btn');
    if (delBtn) delBtn.style.display = (devicesState.devices || []).length > 1 ? 'inline-flex' : 'none';
    document.getElementById('device-settings-modal').style.display = 'flex';
};
window.closeDeviceSettingsModal = function() {
    const m = document.getElementById('device-settings-modal');
    if (m) m.style.display = 'none';
};
window.saveDeviceSettingsModal = async function() {
    const did = document.getElementById('dev-set-id').value;
    const body = {
        name: document.getElementById('dev-set-name').value.trim(),
        model: document.getElementById('dev-set-model').value,
        brightness: Number(document.getElementById('dev-set-brightness').value || 100),
        rotation: Number(document.getElementById('dev-set-rotation').value || 1),
        grid_cols: Number((document.getElementById('dev-set-grid')?.value || '5x3').split('x')[0] || 5),
        grid_rows: Number((document.getElementById('dev-set-grid')?.value || '5x3').split('x')[1] || 3),
    };
    try {
        const r = await fetch(`/api/devices/${encodeURIComponent(did)}/update`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        if (r.ok) {
            applyDevicesPayload(await r.json());
            closeDeviceSettingsModal();
            showToast('Device settings saved');
        }
    } catch {}
};
window.calibrateSelectedModalDevice = async function() {
    const did = document.getElementById('dev-set-id').value;
    try {
        const r = await fetch(`/api/devices/${encodeURIComponent(did)}/calibrate`, { method: 'POST' });
        const d = await r.json();
        if (!r.ok) customAlert('Device Offline', d.message || 'Connect this device over USB first.');
        else showToast(d.message);
    } catch {}
};
window.toggleSelectedModalDeviceConn = async function() {
    const did = document.getElementById('dev-set-id').value;
    const dev = (devicesState.devices || []).find(x => x.id === did);
    if (!dev) return;
    const ep = dev.connected ? 'disconnect' : 'connect';
    try {
        const r = await fetch(`/api/devices/${encodeURIComponent(did)}/${ep}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ port: 'AUTO' })
        });
        const d = await r.json();
        if (r.ok) {
            applyDevicesPayload(d);
            openDeviceSettingsModal(did);
            showToast(dev.connected ? 'Disconnected' : 'Connected');
        } else {
            customAlert('Connection', d.message || 'Could not reach device.');
        }
    } catch {}
};
window.deleteSelectedModalDevice = function() {
    const did = document.getElementById('dev-set-id').value;
    const dev = (devicesState.devices || []).find(x => x.id === did);
    if (!dev) return;
    customConfirm('Remove Device', `Remove "${dev.name}" and its saved layouts?`, async () => {
        try {
            const r = await fetch(`/api/devices/${encodeURIComponent(did)}`, { method: 'DELETE' });
            const d = await r.json();
            if (r.ok) {
                applyDevicesPayload(d);
                closeDeviceSettingsModal();
                showToast(`Removed ${dev.name}`);
            } else {
                customAlert('Cannot Remove', d.message || 'Failed to remove device.');
            }
        } catch {}
    }, 'Remove');
};

window.openDeviceFirmware = function(deviceId) {
    firmwareTargetDeviceId = deviceId || devicesState.active_device_id;
    const dev = (devicesState.devices || []).find(x => x.id === firmwareTargetDeviceId);
    if (dev) {
        const bSel = document.getElementById('flasher-board-select');
        if (bSel && dev.model) {
            bSel.value = dev.model;
            onFlasherBoardChange();
        }
    }
    switchNavPage('Firmware Flasher');
};

function updateConsumerFirmwareView() {
    const devs = devicesState.devices || [];
    const dev = devs.find(x => x.id === (firmwareTargetDeviceId || devicesState.active_device_id)) || devs[0];
    const nameEl = document.getElementById('fw-consumer-device-name');
    const pillEl = document.getElementById('fw-consumer-status-pill');
    const verEl = document.getElementById('fw-consumer-version-line');
    const btnEl = document.getElementById('flasher-go-btn');
    if (!dev || !nameEl || !pillEl || !verEl || !btnEl) return;

    nameEl.textContent = `${dev.name} (${dev.model_name})`;
    if (dev.fw_status === 'up_to_date') {
        pillEl.textContent = '✓ Up to date';
        pillEl.style.background = 'rgba(74,222,128,0.16)';
        pillEl.style.color = '#4ade80';
        verEl.textContent = `Installed firmware v${dev.fw_version} is the latest available version.`;
        btnEl.textContent = 'Reinstall Firmware';
    } else if (dev.fw_status === 'update_available') {
        pillEl.textContent = '↑ Update available';
        pillEl.style.background = 'rgba(251,191,36,0.18)';
        pillEl.style.color = '#fbbf24';
        verEl.textContent = `Version v${dev.latest_fw_version} is ready to install (currently on v${dev.fw_version}).`;
        btnEl.textContent = 'Update Firmware';
    } else if (dev.connected) {
        pillEl.textContent = 'Ready to install';
        pillEl.style.background = 'rgba(56,189,248,0.16)';
        pillEl.style.color = '#38bdf8';
        verEl.textContent = `Connected and ready to install Zandeck firmware v${dev.latest_fw_version}.`;
        btnEl.textContent = 'Install Firmware';
    } else {
        pillEl.textContent = 'Not connected';
        pillEl.style.background = 'rgba(148,163,184,0.16)';
        pillEl.style.color = 'var(--muted)';
        verEl.textContent = `Plug in your ${dev.model_name} via USB to install or update to firmware v${dev.latest_fw_version}.`;
        btnEl.textContent = 'Install Firmware';
    }
}

let folderNavStack = [];

function renderFolderBreadcrumb() {
    const bar = document.getElementById('folder-breadcrumb-bar');
    const trail = document.getElementById('folder-breadcrumb-trail');
    if (!bar || !trail) return;
    const inFolder = String(activeProfileName || '').startsWith('__folder__');
    if (!inFolder) {
        bar.style.display = 'none';
        return;
    }
    bar.style.display = 'flex';
    const cleanName = (k) => String(k || '').startsWith('__folder__') ? String(k).replace(/^__folder__/, '') : String(k || '');
    const parts = [...(folderNavStack || []), activeProfileName].map(cleanName);
    trail.innerHTML = parts.map((p, idx) =>
        idx === parts.length - 1
            ? `<strong style="color:var(--text);">${_escDevHtml(p)}</strong>`
            : `<span>${_escDevHtml(p)}</span><span style="opacity:0.5;">&rsaquo;</span>`
    ).join('');
}

window.openSelectedFolderForEdit = function() {
    if (!activeSlotId) return;
    const fName = (document.getElementById('input-folder-name')?.value || labelInput.value || 'Folder').trim();
    let fId = (document.getElementById('input-folder-id')?.value || '').trim();
    if (!fId) {
        fId = `f_${activeSlotId}_${Date.now() % 100000}`;
        const idEl = document.getElementById('input-folder-id');
        if (idEl) idEl.value = fId;
    }
    document.getElementById('save-slot-btn').click();
    setTimeout(() => wsSend({ type: 'open_folder', folder_id: fId, name: fName }), 80);
};

window.updateLongPressUI = function() {
    const act = document.getElementById('lp-action-select')?.value || '';
    const wrap = document.getElementById('lp-args-wrap');
    const lbl = document.getElementById('lp-args-label');
    const inp = document.getElementById('lp-args');
    const badge = document.getElementById('lp-summary-badge');
    if (badge) {
        badge.textContent = act ? act.replace('_', ' ') : 'Off';
        badge.style.color = act ? 'var(--accent)' : 'var(--muted)';
    }
    const needsArg = ['hotkey', 'launch', 'write', 'profile_swap'].includes(act);
    if (wrap) wrap.style.display = needsArg ? 'block' : 'none';
    if (lbl && inp) {
        if (act === 'hotkey') { lbl.textContent = 'Hotkey Combo'; inp.placeholder = 'e.g. ctrl+shift+m'; }
        else if (act === 'launch') { lbl.textContent = 'App Path or URL'; inp.placeholder = 'e.g. https://youtube.com'; }
        else if (act === 'write') { lbl.textContent = 'Text to Type'; inp.placeholder = 'Text snippet...'; }
        else if (act === 'profile_swap') { lbl.textContent = 'Target Layout Name'; inp.placeholder = 'e.g. Default Profile'; }
    }
};

function loadLongPressIntoInspector(config) {
    const sel = document.getElementById('lp-action-select');
    const inp = document.getElementById('lp-args');
    const del = document.getElementById('lp-delay');
    const det = document.getElementById('long-press-details');
    if (!sel || !inp || !del) return;
    const lp = (config && typeof config.long_press === 'object' && config.long_press) ? config.long_press : null;
    if (!lp || !lp.action) {
        sel.value = '';
        inp.value = '';
        del.value = '550';
        if (det) det.open = false;
        updateLongPressUI();
        return;
    }
    const a = lp.action;
    const args = Array.isArray(lp.args) ? lp.args : [];
    if (a === 'hotkey' && args.length === 1 && args[0] === 'play/pause media') sel.value = 'media_play';
    else if (a === 'hotkey' && args.length === 1 && args[0] === 'next track') sel.value = 'media_next';
    else if (a === 'hotkey' && args.length === 1 && args[0] === 'previous track') sel.value = 'media_prev';
    else if (a === 'hotkey' && args.length === 1 && args[0] === 'volume mute') sel.value = 'vol_mute';
    else {
        sel.value = a;
        inp.value = a === 'hotkey' ? args.join('+') : (args[0] || '');
    }
    del.value = String(lp.delay_ms || 550);
    if (det) det.open = true;
    updateLongPressUI();
}

function buildLongPressPayload() {
    const selVal = document.getElementById('lp-action-select')?.value || '';
    if (!selVal) return null;
    const delay_ms = Number(document.getElementById('lp-delay')?.value || 550);
    const raw = (document.getElementById('lp-args')?.value || '').trim();
    if (selVal === 'media_play') return { action: 'hotkey', args: ['play/pause media'], delay_ms };
    if (selVal === 'media_next') return { action: 'hotkey', args: ['next track'], delay_ms };
    if (selVal === 'media_prev') return { action: 'hotkey', args: ['previous track'], delay_ms };
    if (selVal === 'vol_mute') return { action: 'hotkey', args: ['volume mute'], delay_ms };
    if (selVal === 'hotkey') return { action: 'hotkey', args: raw.split('+').map(s => s.trim().toLowerCase()).filter(Boolean), delay_ms };
    return { action: selVal, args: raw ? [raw] : [], delay_ms };
}

window.updateDoubleTapUI = function() {
    const act = document.getElementById('dt-action-select')?.value || '';
    const wrap = document.getElementById('dt-args-wrap');
    const lbl = document.getElementById('dt-args-label');
    const inp = document.getElementById('dt-args');
    const badge = document.getElementById('dt-summary-badge');
    const needsArg = ['hotkey', 'launch', 'write', 'profile_swap'].includes(act);
    if (wrap) wrap.style.display = needsArg ? 'block' : 'none';
    if (badge) badge.textContent = act ? (document.querySelector(`#dt-action-select option[value="${act}"]`)?.textContent || act) : 'Off';
    if (lbl && inp) {
        if (act === 'hotkey') { lbl.textContent = 'Hotkey Combo'; inp.placeholder = 'e.g. ctrl+shift+m'; }
        else if (act === 'launch') { lbl.textContent = 'App Path or URL'; inp.placeholder = 'e.g. https://spotify.com'; }
        else if (act === 'write') { lbl.textContent = 'Text to Type'; inp.placeholder = 'Text snippet...'; }
        else if (act === 'profile_swap') { lbl.textContent = 'Target Layout Name'; inp.placeholder = 'e.g. Default Profile'; }
    }
};

function loadDoubleTapIntoInspector(config) {
    const sel = document.getElementById('dt-action-select');
    const inp = document.getElementById('dt-args');
    const win = document.getElementById('dt-window');
    const det = document.getElementById('double-tap-details');
    if (!sel || !inp || !win) return;
    const dt = (config && typeof config.double_tap === 'object' && config.double_tap) ? config.double_tap : null;
    if (!dt || !dt.action) {
        sel.value = '';
        inp.value = '';
        win.value = '320';
        if (det) det.open = false;
        updateDoubleTapUI();
        return;
    }
    const a = dt.action;
    const args = Array.isArray(dt.args) ? dt.args : [];
    if (a === 'hotkey' && args.length === 1 && args[0] === 'play/pause media') sel.value = 'media_play';
    else if (a === 'hotkey' && args.length === 1 && args[0] === 'next track') sel.value = 'media_next';
    else if (a === 'hotkey' && args.length === 1 && args[0] === 'previous track') sel.value = 'media_prev';
    else if (a === 'hotkey' && args.length === 1 && args[0] === 'volume mute') sel.value = 'vol_mute';
    else {
        sel.value = a;
        inp.value = a === 'hotkey' ? args.join('+') : (args[0] || '');
    }
    win.value = String(dt.window_ms || 320);
    if (det) det.open = true;
    updateDoubleTapUI();
}

function buildDoubleTapPayload() {
    const selVal = document.getElementById('dt-action-select')?.value || '';
    if (!selVal) return null;
    const window_ms = Number(document.getElementById('dt-window')?.value || 320);
    const raw = (document.getElementById('dt-args')?.value || '').trim();
    if (selVal === 'media_play') return { action: 'hotkey', args: ['play/pause media'], window_ms };
    if (selVal === 'media_next') return { action: 'hotkey', args: ['next track'], window_ms };
    if (selVal === 'media_prev') return { action: 'hotkey', args: ['previous track'], window_ms };
    if (selVal === 'vol_mute') return { action: 'hotkey', args: ['volume mute'], window_ms };
    if (selVal === 'hotkey') return { action: 'hotkey', args: raw.split('+').map(s => s.trim().toLowerCase()).filter(Boolean), window_ms };
    return { action: selVal, args: raw ? [raw] : [], window_ms };
}

window.importZandeckBundle = async function(inputEl) {
    const file = inputEl && inputEl.files ? inputEl.files[0] : null;
    if (!file) return;
    if (file.name && file.name.toLowerCase().endsWith('.json')) {
        try {
            const parsed = JSON.parse(await file.text());
            wsSend({ type: 'import_config', data: parsed });
            showToast('Imported legacy JSON configuration');
        } catch {
            customAlert('Import Failed', 'Please choose a valid .zandeck or .json file.');
        } finally {
            inputEl.value = '';
        }
        return;
    }
    const fd = new FormData();
    fd.append('file', file);
    try {
        const r = await fetch('/api/deck/import', { method: 'POST', body: fd });
        const d = await r.json();
        if (!r.ok) {
            customAlert('Import Failed', d.message || 'Could not import .zandeck file.');
        } else {
            showToast(`Imported "${d.profile}" (${d.assets_imported || 0} assets, ${d.folders_imported || 0} folders)`);
        }
    } catch {
        customAlert('Import Failed', 'Could not upload .zandeck file.');
    } finally {
        inputEl.value = '';
    }
};

let cachedRunningWindowApps = [];

window.setAutoSwitchHomeProfile = function(profName) {
    persistSettings({ auto_switch_home_profile: String(profName || '') });
};

window.refreshRunningWindowApps = async function(notify = false) {
    try {
        const r = await fetch('/api/system/running-apps');
        if (!r.ok) return;
        const d = await r.json();
        cachedRunningWindowApps = Array.isArray(d.apps) ? d.apps : [];
        renderProfilesUI();
        if (notify) showToast(`Found ${cachedRunningWindowApps.length} open apps`);
    } catch {}
};

window.checkForAppUpdates = async function(manual = false) {
    const btn = document.getElementById('settings-check-update-btn');
    const st = document.getElementById('settings-update-status');
    const pill = document.getElementById('header-update-btn');
    if (manual && btn) { btn.disabled = true; btn.textContent = 'Checking...'; }
    try {
        const r = await fetch(`/api/updates/check?force=${manual ? 1 : 0}`);
        if (!r.ok) return;
        const d = await r.json();
        if (d.update_available) {
            if (pill) {
                pill.href = d.release_url || 'https://github.com/ProZmonkey7/Zandeck/releases';
                pill.textContent = `↑ v${d.latest_version} available`;
                pill.style.display = 'inline-flex';
            }
            if (st) {
                st.innerHTML = `v${_escDevHtml(d.current_version)} installed &middot; <a href="${_escDevHtml(d.release_url)}" target="_blank" rel="noopener" style="color:#fbbf24; font-weight:700;">Update v${_escDevHtml(d.latest_version)} available</a>`;
            }
            if (manual) showToast(`Update v${d.latest_version} is available!`);
        } else {
            if (pill) pill.style.display = 'none';
            if (st) st.textContent = d.checked ? `Zandeck Studio v${d.current_version} - Up to date` : `Zandeck Studio v${d.current_version}`;
            if (manual) showToast(d.checked ? 'You are up to date!' : 'Could not reach GitHub Releases.');
        }
    } catch {
        if (manual) showToast('Could not reach GitHub Releases.');
    } finally {
        if (manual && btn) { btn.disabled = false; btn.textContent = 'Check for Updates'; }
    }
};

