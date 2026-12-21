const CORE_EXAMPLE_LAYOUTS = [
    { id: 'streaming_obs',  name: 'Streaming & OBS Studio',        desc: 'OBS scenes, stream/record, Discord voice & Spotify' },
    { id: 'video_editing',  name: 'Video Editing & Studio',        desc: 'Select, cut, ripple delete, timeline zoom, markers & export' },
    { id: 'coding_dev',     name: 'Coding & Developer Workflow',   desc: 'Terminal, Git status/pull/push, debug, format & window snap' },
    { id: 'everyday_media', name: 'Everyday Productivity & Media', desc: 'Media controls, snip, clipboard, window snap & Spotify' },
    { id: 'system_monitor', name: 'System & Network Monitor',      desc: 'CPU/GPU load & temps, RAM, Disk, Net speed, Ping & IPs' }
];

function buildExampleTemplate(templateId) {
    const S = makeTemplateSlot;
    if (templateId === 'streaming_obs') {
        return {
            name: 'Streaming & OBS Studio',
            slots: {
                '1':  S('Scene 1\nMain',       'hotkey',         ['ctrl', 'shift', 'f1'],  '',        'camera'),
                '2':  S('Scene 2\nBRB',        'hotkey',         ['ctrl', 'shift', 'f2'],  '',        'camera'),
                '3':  S('Scene 3\nChatting',   'hotkey',         ['ctrl', 'shift', 'f3'],  '',        'camera'),
                '4':  S('Go Live\nStream',     'hotkey',         ['ctrl', 'shift', 'f9'],  '#d92020', 'globe_ext'),
                '5':  S('Record\nToggle',      'hotkey',         ['ctrl', 'shift', 'f10'], '#b91c1c', 'media'),
                '6':  S('Discord\nMute',       'discord_mute',   [],                       '#6d28d9', 'mute'),
                '7':  S('Discord\nDeafen',     'discord_deafen', [],                       '#6d28d9', 'deafen'),
                '8':  S('Noise\nFilter',       'discord_noise',  [],                       '',        'noise'),
                '9':  S('Discord\nVol +10%',   'discord_volume', ['up', 10],               '',        'vol_up'),
                '10': S('Discord\nVol -10%',   'discord_volume', ['down', 10],             '',        'vol_down'),
                '11': S('Save\nReplay',        'hotkey',         ['ctrl', 'shift', 'f11'], '#15803d', 'disk'),
                '12': S('Spotify\nPlay',       'spotify',        ['play_pause', ''],       '',        'spotify'),
                '13': S('Now\nPlaying',        'widget',         ['spotify_now'],          '',        'music'),
                '15': S('VC\nMembers',         'widget',         ['discord_vc'],           '',        'vc_users')
            }
        };
    }
    if (templateId === 'video_editing') {
        return {
            name: 'Video Editing & Studio',
            slots: {
                '1':  S('Select\nTool',        'hotkey', ['v'],                 '',        'clicker'),
                '2':  S('Razor\nCut',          'hotkey', ['ctrl', 'b'],         '#b91c1c', 'hotkey'),
                '3':  S('Ripple\nDelete',      'hotkey', ['shift', 'delete'],   '#991b1b', 'toggle'),
                '4':  S('Undo',                'hotkey', ['ctrl', 'z'],         '',        'prev_track'),
                '5':  S('Redo',                'hotkey', ['ctrl', 'shift', 'z'],'',        'next_track'),
                '6':  S('Zoom In\nTimeline',   'hotkey', ['ctrl', '='],         '',        'vol_up'),
                '7':  S('Zoom Out\nTimeline',  'hotkey', ['ctrl', '-'],         '',        'vol_down'),
                '8':  S('Fit\nTimeline',       'hotkey', ['shift', 'z'],        '',        'window'),
                '9':  S('Add\nMarker',         'hotkey', ['m'],                 '#b45309', 'channel'),
                '10': S('Play /\nPause',       'hotkey', ['space'],             '#15803d', 'media'),
                '11': S('Save\nProject',       'hotkey', ['ctrl', 's'],         '#15803d', 'disk'),
                '12': S('Export\nMedia',       'hotkey', ['ctrl', 'm'],         '#0369a1', 'launch'),
                '14': S('CPU\nLoad',           'widget', ['cpu'],               '',        'cpu'),
                '15': S('RAM\nUsage',          'widget', ['ram'],               '',        'ram')
            }
        };
    }
    if (templateId === 'coding_dev') {
        return {
            name: 'Coding & Developer Workflow',
            slots: {
                '1':  S('Toggle\nTerminal',    'hotkey',      ['ctrl', '`'],           '',        'hotkey'),
                '2':  S('Git\nStatus',         'sequence',    [[{ type: 'write', value: 'git status' }, { type: 'hotkey', value: 'enter' }]], '', 'service'),
                '3':  S('Git Pull',            'sequence',    [[{ type: 'write', value: 'git pull' },   { type: 'hotkey', value: 'enter' }]], '#0369a1', 'network'),
                '4':  S('Git Push',            'sequence',    [[{ type: 'write', value: 'git push' },   { type: 'hotkey', value: 'enter' }]], '#15803d', 'launch'),
                '5':  S('Run /\nDebug',        'hotkey',      ['f5'],                  '#15803d', 'media'),
                '6':  S('Format\nDoc',         'hotkey',      ['shift', 'alt', 'f'],   '',        'text'),
                '7':  S('Comment\nLine',       'hotkey',      ['ctrl', '/'],           '',        'hotkey'),
                '8':  S('Command\nPalette',    'hotkey',      ['ctrl', 'shift', 'p'],  '',        'multi'),
                '9':  S('Quick\nOpen',         'hotkey',      ['ctrl', 'p'],           '',        'folder'),
                '10': S('Localhost\n:3000',    'launch',      ['http://localhost:3000'], '',      'website'),
                '11': S('Snap\nLeft',          'window_ctrl', ['snap_left'],           '',        'window'),
                '12': S('Snap\nRight',         'window_ctrl', ['snap_right'],          '',        'window'),
                '13': S('Pin On\nTop',         'window_ctrl', ['always_on_top'],       '#6d28d9', 'window'),
                '14': S('CPU\nLoad',           'widget',      ['cpu'],                 '',        'cpu'),
                '15': S('Focus\nTimer',        'widget',      ['timer'],               '',        'timer')
            }
        };
    }
    if (templateId === 'system_monitor') {
        return {
            name: 'System & Network Monitor',
            slots: {
                '1':  S('CPU\nLoad',     'widget',       ['cpu'],           '',        'cpu'),
                '2':  S('CPU\nTemp',     'widget',       ['cpu_temp'],      '',        'cpu'),
                '3':  S('GPU\nLoad',     'widget',       ['gpu'],           '',        'gpu'),
                '4':  S('GPU\nTemp',     'widget',       ['gpu_temp'],      '',        'gpu'),
                '5':  S('RAM\nUsage',    'widget',       ['ram'],           '',        'ram'),
                '6':  S('Disk C:',       'widget',       ['disk', 'C:\\'],  '',        'disk'),
                '7':  S('Net\nSpeed',    'widget',       ['net_speed'],     '',        'network'),
                '8':  S('Ping\n1.1.1.1', 'widget',       ['ping', '1.1.1.1'], '',      'ping'),
                '9':  S('LAN IP',        'widget',       ['lan_ip'],        '',        'ip'),
                '10': S('Public\nIP',    'widget',       ['ext_ip'],        '',        'globe_ext'),
                '11': S('Uptime',        'widget',       ['uptime'],        '',        'uptime'),
                '12': S('Clock',         'widget',       ['time'],          '',        'clock'),
                '13': S('Timer',         'widget',       ['timer'],         '',        'timer'),
                '14': S('Terminal',      'launch',       ['wt.exe'],        '',        'launch'),
                '15': S('Lock PC',       'system_power', ['lock'],          '#991b1b', 'power')
            }
        };
    }
    if (templateId === 'everyday_media') {
        return {
            name: 'Everyday Productivity & Media',
            slots: {
                '1':  S('Prev\nTrack',       'hotkey',       ['previous track'],        '',        'prev_track'),
                '2':  S('Play /\nPause',     'hotkey',       ['play/pause media'],      '#15803d', 'media'),
                '3':  S('Next\nTrack',       'hotkey',       ['next track'],            '',        'next_track'),
                '4':  S('Vol Down',          'hotkey',       ['volume down'],           '',        'vol_down'),
                '5':  S('Vol Up',            'hotkey',       ['volume up'],             '',        'vol_up'),
                '6':  S('Mute\nAudio',       'hotkey',       ['volume mute'],           '#b91c1c', 'vol_mute'),
                '7':  S('Screen\nSnip',      'hotkey',       ['windows', 'shift', 's'], '',        'camera'),
                '8':  S('Clipboard\nHistory','hotkey',       ['windows', 'v'],          '',        'clipboard'),
                '9':  S('Snap\nLeft',        'window_ctrl',  ['snap_left'],             '',        'window'),
                '10': S('Snap\nRight',       'window_ctrl',  ['snap_right'],            '',        'window'),
                '11': S('Spotify\nNow',      'widget',       ['spotify_now'],           '',        'spotify'),
                '12': S('Clock',             'widget',       ['time'],                  '',        'clock'),
                '13': S('Disk C:',           'widget',       ['disk', 'C:\\'],          '',        'disk'),
                '14': S('Net\nSpeed',        'widget',       ['net_speed'],             '',        'network'),
                '15': S('Lock PC',           'system_power', ['lock'],                  '#991b1b', 'power')
            }
        };
    }
    // Clean Default Starter layout
    return {
        name: 'Default Starter',
        slots: {
            '1':  S('Prev\nTrack',     'hotkey',         ['previous track'],        '',        'prev_track'),
            '2':  S('Play /\nPause',   'hotkey',         ['play/pause media'],      '#15803d', 'media'),
            '3':  S('Next\nTrack',     'hotkey',         ['next track'],            '',        'next_track'),
            '4':  S('Vol Down',        'hotkey',         ['volume down'],           '',        'vol_down'),
            '5':  S('Vol Up',          'hotkey',         ['volume up'],             '',        'vol_up'),
            '6':  S('Mute\nAudio',     'hotkey',         ['volume mute'],           '#b91c1c', 'vol_mute'),
            '7':  S('Discord\nMute',   'discord_mute',   [],                        '#6d28d9', 'mute'),
            '8':  S('Discord\nDeafen', 'discord_deafen', [],                        '#6d28d9', 'deafen'),
            '9':  S('Screen\nSnip',    'hotkey',         ['windows', 'shift', 's'], '',        'camera'),
            '10': S('Browser',         'launch',         ['https://google.com'],    '',        'website'),
            '11': S('Clock',           'widget',         ['time'],                  '',        'clock'),
            '12': S('CPU\nLoad',       'widget',         ['cpu'],                   '',        'cpu'),
            '13': S('RAM\nUsage',      'widget',         ['ram'],                   '',        'ram'),
            '14': S('Timer',           'widget',         ['timer'],                 '',        'timer'),
            '15': S('Lock PC',         'system_power',   ['lock'],                  '#991b1b', 'power')
        }
    };
}

function renderExampleLayoutsDropdown() {
    const menu = document.getElementById('example-layouts-dropdown');
    if (!menu) return;
    menu.textContent = '';

    const addHeader = (text) => {
        const h = document.createElement('div');
        h.style.cssText = 'padding:6px 12px 4px; font-size:10px; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:var(--muted); border-top:1px solid var(--border); margin-top:4px;';
        if (!menu.childElementCount) { h.style.borderTop = 'none'; h.style.marginTop = '0'; }
        h.textContent = text;
        menu.appendChild(h);
    };

    addHeader('Core Layouts');
    CORE_EXAMPLE_LAYOUTS.forEach(item => {
        const row = document.createElement('div');
        row.className = 'dropdown-item';
        row.onclick = () => addExampleTemplate(item.id);
        row.innerHTML = `<div style="display:flex; flex-direction:column; gap:2px; white-space:normal;">` +
            `<strong style="font-size:12px;">${item.name}</strong>` +
            `<span style="font-size:11px; color:var(--muted);">${item.desc}</span>` +
            `</div>`;
        menu.appendChild(row);
    });

    const addonBoards = [];
    (installedAddons || []).forEach(addon => {
        if (!addon || !addon.enabled || !Array.isArray(addon.example_boards)) return;
        addon.example_boards.forEach(board => {
            if (board && board.slots && Object.keys(board.slots).length) {
                addonBoards.push({ addon, board });
            }
        });
    });

    if (addonBoards.length) {
        addHeader('Add-On Layouts');
        addonBoards.forEach(({ addon, board }) => {
            const row = document.createElement('div');
            row.className = 'dropdown-item';
            row.onclick = () => addAddonExampleBoard(addon.id, board.id);
            const wrap = document.createElement('div');
            wrap.style.cssText = 'display:flex; flex-direction:column; gap:2px; white-space:normal;';
            const top = document.createElement('div');
            top.style.cssText = 'display:flex; align-items:center; justify-content:space-between; gap:8px;';
            const title = document.createElement('strong');
            title.style.fontSize = '12px';
            title.textContent = board.name;
            const badge = document.createElement('span');
            badge.style.cssText = 'display:inline-flex; align-items:center; gap:4px; font-size:10px; color:var(--muted); background:var(--bg); border:1px solid var(--border); padding:1px 6px; border-radius:999px; flex-shrink:0;';
            const dot = document.createElement('span');
            dot.style.cssText = `width:6px; height:6px; border-radius:999px; background:${addon.color || 'var(--accent)'};`;
            badge.appendChild(dot);
            badge.appendChild(document.createTextNode(addon.name || addon.id));
            top.appendChild(title);
            top.appendChild(badge);
            const desc = document.createElement('span');
            desc.style.cssText = 'font-size:11px; color:var(--muted);';
            desc.textContent = board.description || '';
            wrap.appendChild(top);
            if (board.description) wrap.appendChild(desc);
            row.appendChild(wrap);
            menu.appendChild(row);
        });
    }
}

window.addAddonExampleBoard = function(addonId, boardId) {
    document.querySelectorAll('.dropdown').forEach(d => d.classList.remove('open'));
    const addon = (installedAddons || []).find(a => a && a.enabled && a.id === addonId);
    if (!addon || !Array.isArray(addon.example_boards)) return;
    const board = addon.example_boards.find(b => b && b.id === boardId);
    if (!board || !board.slots) return;
    const setId = appSettings.icon_set || 'default';
    const resolvedSlots = {};
    Object.entries(board.slots).forEach(([sid, scfg]) => {
        const copy = { ...scfg };
        if (!copy.image && copy.iconKey) {
            copy.image = getIconDataUri(copy.iconKey, setId);
        }
        resolvedSlots[sid] = copy;
    });
    wsSend({
        type: 'add_profile_with_slots',
        profile: board.name,
        slots: resolvedSlots
    });
    showToast(`Added "${board.name}" (${addon.name})`);
};

window.addExampleTemplate = function(templateId) {
    document.querySelectorAll('.dropdown').forEach(d => d.classList.remove('open'));
    const tpl = buildExampleTemplate(templateId);
    if (!tpl) return;
    wsSend({
        type: 'add_profile_with_slots',
        profile: tpl.name,
        slots: tpl.slots
    });
    showToast(`Added "${tpl.name}" layout page`);
};

window.confirmRestoreDefaultStarter = function() {
    customConfirm(
        'Restore Default Starter Profile?',
        'Are you sure you want to add a clean Default Starter 15-key layout page? None of your existing layouts or custom profiles will be overwritten.',
        () => {
            const tpl = buildExampleTemplate('default_starter');
            wsSend({
                type: 'add_profile_with_slots',
                profile: tpl.name,
                slots: tpl.slots
            });
            showToast('Added clean "Default Starter" layout page');
        },
        'Yes, Add Starter Page'
    );
};

