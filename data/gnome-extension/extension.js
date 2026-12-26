// Diz ao Challenger qual janela está em foco e quais janelas existem: no Wayland só o GNOME sabe.
// Não mexe em janela nenhuma. A única coisa que desenha é o véu: um painel escuro por cima do
// conteúdo da janela de um site em descanso, como filho do ator dela. Janelas acima continuam
// por cima do véu, e o navegador segue rodando por baixo, intocado (os agentes seguem trabalhando).
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE = `<node>
  <interface name="io.github.luiz_nast.Challenger.Focus">
    <method name="Get">
      <arg type="s" direction="out" name="wm_class"/>
      <arg type="s" direction="out" name="title"/>
      <arg type="u" direction="out" name="pid"/>
    </method>
    <method name="Windows">
      <arg type="a(tss)" direction="out" name="windows"/>
    </method>
    <method name="Veil">
      <arg type="a(ts)" direction="in" name="veils"/>
    </method>
  </interface>
</node>`;
const PATH = '/io/github/luiz_nast/Challenger/Focus';
const VEIL_STYLE = 'background-color: rgba(4, 8, 7, 0.96);';  // a mesma tela de descanso do daemon
const TEXT_STYLE = 'color: #ecf4ef; font-size: 22px; font-weight: bold; text-align: center;';
const VEIL_SECONDS = 5;  // sem pedido novo do daemon nesse prazo, os véus saem (daemon parado não prende a tela)

export default class ChallengerFocus extends Extension {
    enable() {
        this._veils = new Map();  // MetaWindow -> {bin, label, sizeId, destroyId}
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, PATH);
    }

    disable() {
        this._dbus.unexport();
        this._dbus = null;
        this._setVeils(new Map());
        this._veils = null;
    }

    Get() {
        const w = global.display.focus_window;
        // PID -1 (janela X11 sem _NET_WM_PID) não cabe em uint32.
        return w ? [w.get_wm_class() ?? '', w.get_title() ?? '', Math.max(w.get_pid(), 0)] : ['', '', 0];
    }

    Windows() {
        return global.get_window_actors().map(a => a.meta_window)
            .map(w => [w.get_id(), w.get_wm_class() ?? '', w.get_title() ?? '']);
    }

    Veil(veils) {
        this._setVeils(new Map(veils));
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = veils.length ? GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, VEIL_SECONDS, () => {
            this._timer = 0;
            this._setVeils(new Map());
            return GLib.SOURCE_REMOVE;
        }) : 0;
    }

    _setVeils(wanted) {  // wanted: id da janela -> texto
        for (const [w, v] of [...this._veils]) {
            if (!wanted.has(w.get_id()))
                this._drop(w, v);
        }
        if (!wanted.size && this._timer) {
            GLib.source_remove(this._timer);
            this._timer = 0;
        }
        for (const actor of global.get_window_actors()) {
            const w = actor.meta_window, text = wanted.get(w.get_id());
            if (text === undefined)
                continue;
            let v = this._veils.get(w);
            if (!v) {
                v = {label: new St.Label({style: TEXT_STYLE, x_align: Clutter.ActorAlign.CENTER,
                    y_align: Clutter.ActorAlign.CENTER})};
                // reactive: o ponteiro para no véu, não na superfície do navegador (clique só dá foco).
                v.bin = new St.Bin({style: VEIL_STYLE, reactive: true, child: v.label});
                actor.add_child(v.bin);
                v.sizeId = w.connect('size-changed', () => this._fit(w, v));
                v.destroyId = actor.connect('destroy', () => this._veils?.delete(w));
                this._veils.set(w, v);
            }
            v.label.text = text;
            this._fit(w, v);
        }
    }

    _fit(w, v) {  // cobre o quadro da janela, sem a sombra em volta
        const frame = w.get_frame_rect(), buffer = w.get_buffer_rect();
        v.bin.set_position(frame.x - buffer.x, frame.y - buffer.y);
        v.bin.set_size(frame.width, frame.height);
        v.bin.get_parent()?.set_child_above_sibling(v.bin, null);  // janela X11 troca a superfície por cima
    }

    _drop(w, v) {
        w.disconnect(v.sizeId);
        v.bin.get_parent()?.disconnect(v.destroyId);
        v.bin.destroy();
        this._veils.delete(w);
    }
}
