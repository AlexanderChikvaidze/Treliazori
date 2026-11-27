"""
CyclesAOVRebuild for Nuke
--------------------------
Rebuilds a Blender Cycles beauty from its light passes:

    (Dir + Ind) * Col   for Diffuse, Glossy, Transmission
    Dir + Ind           for Volume
    Emit, Env           as-is

then sums everything, with per-component grading, mute, mask support,
a remainder (Combined - rebuild) safety net and a difference check.

Install:
  1. Put this file in your ~/.nuke folder.
  2. Add to ~/.nuke/menu.py:
        import CyclesAOVRebuild
        nuke.menu('Nodes').addCommand('Custom/Cycles AOV Rebuild', 'CyclesAOVRebuild.create()')
  3. Restart Nuke. Select your Read node, then Nodes toolbar > Custom > Cycles AOV Rebuild.
"""

import nuke

# Each pass lists every name Blender has used for it (short names in older
# versions, long names like "Diffuse_Direct" in newer ones).
# key, label, direct pass, indirect pass, color pass
COMPS = [
    ('diff',  'Diffuse',      ('DiffDir', 'Diffuse_Direct'),
                              ('DiffInd', 'Diffuse_Indirect'),
                              ('DiffCol', 'Diffuse_Color')),
    ('gloss', 'Glossy',       ('GlossDir', 'Glossy_Direct'),
                              ('GlossInd', 'Glossy_Indirect'),
                              ('GlossCol', 'Glossy_Color')),
    ('trans', 'Transmission', ('TransDir', 'Transmission_Direct'),
                              ('TransInd', 'Transmission_Indirect'),
                              ('TransCol', 'Transmission_Color')),
    ('vol',   'Volume',       ('VolumeDir', 'Volume_Direct'),
                              ('VolumeInd', 'Volume_Indirect'),
                              None),
    ('emit',  'Emission',     ('Emit', 'Emission'), None, None),
    ('env',   'Environment',  ('Env', 'Environment'), None, None),
]

DETECT_NAMES = COMPS[0][2]          # view layers are found by their Diffuse Direct pass
COMBINED_NAMES = ('Combined',)

TOOL_SCRIPT = 'import CyclesAOVRebuild\nCyclesAOVRebuild.rebuild(nuke.thisNode())'


# ---------------------------------------------------------------- public

def create():
    """Create the gizmo, connected to the selected node if there is one."""
    sel = nuke.selectedNodes()
    src = sel[0] if sel else None

    g = nuke.createNode('Group', inpanel=False)
    g.setName('CyclesAOVRebuild', uncollide=True)
    g['tile_color'].setValue(0xff7b2cff)
    _add_knobs(g)

    g.begin()
    try:
        img = nuke.nodes.Input(name='img')
        nuke.nodes.Input(name='mask', xpos=img.xpos() + 150, ypos=img.ypos())
        out = nuke.nodes.Output(xpos=img.xpos(), ypos=img.ypos() + 300)
        out.setInput(0, img)
    finally:
        g.end()

    if src is not None:
        g.setInput(0, src)
        g.setXYpos(src.xpos(), src.ypos() + 120)
        rebuild(g)
    return g


def rebuild(g=None):
    """Detect the view layer and (re)build the internal node tree."""
    g = g or nuke.thisNode()
    src = g.input(0)
    if src is None:
        nuke.message('Connect your Cycles multilayer EXR to the "img" input first.')
        return

    prefixes, layers = _find_prefixes(src)
    if not prefixes:
        nuke.message('No Diffuse Direct pass found in the input.\n\n'
                     'In Blender, enable the Diffuse Direct / Indirect / Color passes '
                     'and render to OpenEXR MultiLayer.')
        return

    wanted = g['viewlayer'].value().strip()
    prefix = None
    for p in prefixes:
        if _clean(p) == wanted:
            prefix = p
            break

    if prefix is None:
        if len(prefixes) == 1:
            prefix = prefixes[0]
        else:
            names = [_clean(p) or '(none)' for p in prefixes]
            panel = nuke.Panel('Cycles AOV Rebuild')
            panel.addEnumerationPulldown('View Layer', ' '.join(names))
            if not panel.show():
                return
            prefix = prefixes[names.index(panel.value('View Layer'))]

    g['viewlayer'].setValue(_clean(prefix))
    g['prefix'].setValue(prefix)

    found, missing_col = _build(g, prefix, layers)

    status = 'View layer: <b>%s</b><br>Found: %s' % (_clean(prefix) or '(none)', ', '.join(found))
    if missing_col:
        status += '<br><font color="orange">No Col pass for: %s (rebuilt as light only)</font>' \
                  % ', '.join(missing_col)
    g['status'].setValue(status)


# ---------------------------------------------------------------- knobs

def _add_knobs(g):
    g.addKnob(nuke.Tab_Knob('aov_tab', 'Cycles AOV Rebuild'))

    g.addKnob(nuke.String_Knob('viewlayer', 'View Layer'))
    g.addKnob(nuke.PyScript_Knob('detect', 'Detect / Rebuild', TOOL_SCRIPT))

    hidden = nuke.String_Knob('prefix', 'prefix')
    hidden.setFlag(nuke.INVISIBLE)
    g.addKnob(hidden)

    g.addKnob(nuke.Text_Knob('status', '',
                             'Connect a Cycles multilayer EXR and click Detect / Rebuild.'))

    g.addKnob(nuke.Text_Knob('global_div', 'Output'))
    g.addKnob(nuke.Enumeration_Knob('mode', 'Output',
                                    ['Rebuild', 'Original Combined', 'Difference Check']))

    rem = nuke.Boolean_Knob('add_remainder', 'Add Remainder')
    rem.setValue(True)
    rem.setFlag(nuke.STARTLINE)
    rem.setTooltip('Adds back (Combined - rebuild) so anything the passes miss '
                   '(shadow catcher, holdouts, unrendered passes) is kept.')
    g.addKnob(rem)

    msk = nuke.Boolean_Knob('use_mask', 'Use Mask Input')
    msk.setTooltip('Limit all grades and mutes to the alpha of the "mask" input '
                   '(e.g. a Cryptomatte).')
    g.addKnob(msk)

    dg = nuke.Double_Knob('diff_gain', 'Difference Gain')
    dg.setRange(1, 100)
    dg.setValue(10)
    g.addKnob(dg)

    for key, label, _d, _i, col in COMPS:
        g.addKnob(nuke.Text_Knob(key + '_div', label))

        on = nuke.Boolean_Knob(key + '_on', 'enable')
        on.setValue(True)
        on.setFlag(nuke.STARTLINE)
        g.addKnob(on)

        if col:
            light = nuke.Color_Knob(key + '_light', 'light')
            light.setValue(1.0)
            light.setTooltip('Grades the Dir + Ind lighting before it is multiplied by color.')
            g.addKnob(light)

        gain = nuke.Color_Knob(key + '_gain', 'gain')
        gain.setValue(1.0)
        g.addKnob(gain)

        sat = nuke.Double_Knob(key + '_sat', 'saturation')
        sat.setRange(0, 2)
        sat.setValue(1.0)
        g.addKnob(sat)


# ---------------------------------------------------------------- build

def _build(g, prefix, layers):
    found, missing_col = [], []

    g.begin()
    try:
        # clear everything except Input / Output
        for n in nuke.allNodes():
            if n.Class() not in ('Input', 'Output'):
                nuke.delete(n)

        ins = sorted(nuke.allNodes('Input'), key=lambda n: int(n['number'].value()))
        img, mask = ins[0], ins[1]
        out = nuke.allNodes('Output')[0]

        x0, y0 = img.xpos(), img.ypos() + 150

        # mask source: full white unless "Use Mask Input" is on
        white = nuke.nodes.Shuffle(inputs=[img], xpos=x0 - 300, ypos=y0)
        white['in'].setValue('rgba')
        white['alpha'].setValue('white')
        msw = nuke.nodes.Switch(inputs=[white, mask], xpos=x0 - 300, ypos=y0 + 60)
        msw['which'].setExpression('parent.use_mask')

        def masked(node):
            node.setInput(1, msw)
            node['maskChannelInput'].setValue('rgba.alpha')
            return node

        def shuf(layer, x, y):
            s = nuke.nodes.Shuffle(inputs=[img], xpos=x, ypos=y, label=layer)
            s['in'].setValue(layer)
            s['alpha'].setValue('black')
            return s

        def merge(op, a, b, x, y):
            return nuke.nodes.Merge2(operation=op, inputs=[b, a], xpos=x, ypos=y)

        def plus_all(nodes, x, y):
            if not nodes:
                return None
            cur = nodes[0]
            for i, n in enumerate(nodes[1:]):
                cur = merge('plus', n, cur, x, y + i * 40)
            return cur

        def link_color(knob, src):
            for idx, ch in enumerate('rgb'):
                knob.setExpression('parent.%s.%s' % (src, ch), idx)

        raws, gradeds = [], []

        for i, (key, label, dirp, indp, colp) in enumerate(COMPS):
            x = x0 + i * 220
            y = y0

            light_srcs = []
            for j, names in enumerate((dirp, indp)):
                layer = _resolve(prefix, names, layers)
                if layer:
                    light_srcs.append(shuf(layer, x + j * 110, y))
            if not light_srcs:
                continue
            found.append(label)

            raw_light = plus_all(light_srcs, x, y + 80)

            col = None
            if colp:
                col_layer = _resolve(prefix, colp, layers)
                if col_layer:
                    col = shuf(col_layer, x + 110, y + 130)
                else:
                    missing_col.append(label)

            if col is not None:
                raw = merge('multiply', col, raw_light, x - 60, y + 200)

                lg = nuke.nodes.Grade(inputs=[raw_light], xpos=x, ypos=y + 160,
                                      label='light')
                lg['channels'].setValue('rgb')
                link_color(lg['white'], key + '_light')
                masked(lg)
                graded = merge('multiply', col, lg, x, y + 220)
            else:
                raw = raw_light
                graded = raw_light

            gg = nuke.nodes.Grade(inputs=[graded], xpos=x, ypos=y + 280, label='gain')
            gg['channels'].setValue('rgb')
            link_color(gg['white'], key + '_gain')
            masked(gg)

            sat = nuke.nodes.Saturation(inputs=[gg], xpos=x, ypos=y + 330)
            sat['channels'].setValue('rgb')
            sat['saturation'].setExpression('parent.%s_sat' % key)
            masked(sat)

            mute = nuke.nodes.Multiply(inputs=[sat], xpos=x, ypos=y + 380, label='enable')
            mute['channels'].setValue('rgb')
            mute['value'].setExpression('parent.%s_on' % key)
            masked(mute)

            raws.append(raw)
            gradeds.append(mute)

        yb = y0 + 480

        raw_sum = plus_all(raws, x0 - 120, yb)
        graded_sum = plus_all(gradeds, x0 + 120, yb)

        # Combined (beauty) for alpha, remainder and difference check
        comb_layer = _resolve(prefix, COMBINED_NAMES, layers)
        if comb_layer:
            comb = nuke.nodes.Shuffle(inputs=[img], xpos=x0 - 400, ypos=yb, label=comb_layer)
            comb['in'].setValue(comb_layer)
        else:
            comb = nuke.nodes.Dot(inputs=[img], xpos=x0 - 400, ypos=yb)

        yc = yb + 40 * max(len(raws), 1) + 60

        remainder = merge('from', raw_sum, comb, x0 - 250, yc)       # Combined - raw rebuild
        final = merge('plus', remainder, graded_sum, x0 + 120, yc + 60)
        final['mix'].setExpression('parent.add_remainder')

        diff = merge('difference', raw_sum, comb, x0 - 400, yc + 60)
        dg = nuke.nodes.Grade(inputs=[diff], xpos=x0 - 400, ypos=yc + 110, label='diff gain')
        dg['channels'].setValue('rgb')
        dg['white'].setExpression('parent.diff_gain')

        sw = nuke.nodes.Switch(inputs=[final, comb, dg], xpos=x0 + 120, ypos=yc + 170)
        sw['which'].setExpression('parent.mode')

        copy = nuke.nodes.Copy(inputs=[sw, comb], xpos=x0 + 120, ypos=yc + 230)
        copy['from0'].setValue('rgba.alpha')
        copy['to0'].setValue('rgba.alpha')

        out.setInput(0, copy)
        out.setXYpos(x0 + 120, yc + 300)
    finally:
        g.end()

    return found, missing_col


# ---------------------------------------------------------------- helpers

def _find_prefixes(node):
    """Return view-layer prefixes (e.g. 'Car_') that have a Diffuse Direct pass."""
    layers = set(c.split('.')[0] for c in node.channels())
    prefixes = set()
    for l in layers:
        for name in DETECT_NAMES:
            if l.endswith(name):
                prefixes.add(l[:-len(name)])
    return sorted(prefixes), layers


def _resolve(prefix, names, layers):
    """Return the first existing layer for any of the pass's possible names."""
    for name in names or ():
        if (prefix + name) in layers:
            return prefix + name
    return None


def _clean(prefix):
    return prefix.rstrip('_.')
