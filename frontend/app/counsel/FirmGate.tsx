"use client";
import { useEffect, useState, type ReactNode } from "react";
import { api, ApiError, apiErrorMessage } from "@/lib/api";
import { loadCaseOverviews } from "@/lib/case-overviews";
import css from "./studio/studio.module.css";

export type Access = {
  enabled: boolean;
  admin: boolean;
  room: string;
  role: string;
};
type Room = { id: string; label: string; role: string; case_id: number | null };
type State = {
  enabled: boolean;
  setup?: boolean;
  name?: string;
  admin: boolean;
  rooms: Room[];
  members: { name: string; active: boolean; pending: boolean }[];
  grants: { member: string; room: string; role: string }[];
  events: { actor: string; action: string; target: string; at: string }[];
};
const sid = "lexflow.firm.session",
  rid = "lexflow.firm.room";
const labels: Record<string, string> = {
  editor: "协作编辑",
  viewer: "只读",
  admin: "管理员",
  private: "个人",
};
function post<T>(url: string, payload: unknown) {
  return api<T>("/firm/" + url, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
function exit() {
  sessionStorage.removeItem(sid);
  sessionStorage.removeItem(rid);
  location.reload();
}
export default function FirmGate({
  children,
}: {
  children: (access: Access) => ReactNode;
}) {
  const [state, set] = useState<State>(),
    [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [code, show] = useState("");
  const [name, identify] = useState(""),
    [password, pass] = useState(""),
    [invite, setInvite] = useState(""),
    [current, old] = useState("");
  const [room, select] = useState(""),
    [target, assign] = useState(""),
    [member, choose] = useState(""),
    [role, access] = useState("viewer"),
    [label, title] = useState(""),
    [cases, list] = useState<{ id: number; title: string }[]>([]),
    [cid, bind] = useState(0);
  async function refresh() {
    const v = await api<State>("/firm/status");
    if (!v.enabled) {
      sessionStorage.removeItem(sid);
      sessionStorage.removeItem(rid);
    }
    const selected = sessionStorage.getItem(rid) || "";
    if (selected && !v.rooms?.some((r) => r.id === selected)) {
      sessionStorage.removeItem(rid);
      location.reload();
      return;
    }
    select(selected);
    set(v);
    if (v.setup) identify("admin");
  }
  function run(fn: () => Promise<void>) {
    wait(true);
    fail("");
    show("");
    void fn()
      .catch((e) => {
        if (
          e instanceof ApiError &&
          e.status === 401 &&
          sessionStorage.getItem(sid) &&
          !state?.name
        ) {
          exit();
          return;
        }
        fail(apiErrorMessage(e, "请求失败，请重试。"));
      })
      .finally(() => wait(false));
  }
  useEffect(() => {
    run(refresh);
  }, []);
  useEffect(() => {
    if (!state?.name) return;
    if (state.admin)
      void loadCaseOverviews()
        .then((x) => list(x.map((t) => t.case)))
        .catch(() => fail("案件列表暂不可用。"));
    const token = sessionStorage.getItem(sid);
    let latest = 0;
    const check = () => {
      if (!token || token !== sessionStorage.getItem(sid)) return;
      const request = ++latest;
      const current = () =>
        request === latest && token === sessionStorage.getItem(sid);
      void api<State>("/firm/status")
        .then((v) => {
          if (!current()) return;
          if (!v.name || v.name !== state.name) return exit();
          if (room && !v.rooms.some((r) => r.id === room)) {
            sessionStorage.removeItem(rid);
            select("");
          }
          if (JSON.stringify(v.rooms) !== JSON.stringify(state.rooms)) set(v);
        })
        .catch((e) => {
          if (current() && e instanceof ApiError && e.status === 401) exit();
        });
    };
    window.addEventListener("focus", check);
    const timer = setInterval(check, 30000);
    return () => {
      latest++;
      window.removeEventListener("focus", check);
      clearInterval(timer);
    };
  }, [state, room]);
  function manage(action: string, payload: Record<string, unknown>) {
    if (
      ["reset", "disable", "revoke"].includes(action) &&
      !window.confirm("确认变更成员权限？之前下载的副本无法收回。")
    )
      return;
    run(async () => {
      const r = await post<{ code?: string; room?: string }>("manage", {
        action,
        ...payload,
      });
      await refresh();
      if (r.code) show(r.code);
      if (r.room) {
        assign(r.room);
        title("");
        bind(0);
      }
    });
  }
  if (state && !state.enabled)
    return children({ enabled: false, admin: true, room: "", role: "private" });
  const chosen = state?.rooms?.find((r) => r.id === room);
  return (
    <>
      <div className={css.root}>
        {error && (
          <div role="alert" className={css.alert}>
            {error}
            <button onClick={() => location.reload()}>刷新</button>
          </div>
        )}
        {!state && !error && <p>正在核对工作台身份…</p>}
        {state && !state.name && (
          <section>
            <h1>{state.setup ? "初始化律所管理员" : "律所工作台登录"}</h1>
            <p>
              {state.setup
                ? "使用部署时配置的初始化码创建管理员账号。"
                : "首次激活或重置时，请填写一次性激活码并设置新密码。日常登录留空激活码。"}
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                run(async () => {
                  const r = await post<{ token: string }>("login", {
                    name,
                    password,
                    code: invite,
                  });
                  pass("");
                  setInvite("");
                  sessionStorage.setItem(sid, r.token);
                  sessionStorage.removeItem(rid);
                  await refresh();
                });
              }}
            >
              <fieldset disabled={busy}>
                <label>
                  账号{" "}
                  <input
                    value={name}
                    required
                    readOnly={state.setup}
                    autoComplete="username"
                    onChange={(e) => identify(e.target.value)}
                  />
                </label>
                <label>
                  密码{" "}
                  <input
                    type="password"
                    minLength={12}
                    maxLength={256}
                    required
                    autoComplete={
                      state.setup ? "new-password" : "current-password"
                    }
                    value={password}
                    onChange={(e) => pass(e.target.value)}
                  />
                </label>
                <label>
                  {state.setup ? "初始化码" : "激活码"}{" "}
                  <input
                    autoComplete="off"
                    type="password"
                    required={state.setup}
                    value={invite}
                    onChange={(e) => setInvite(e.target.value)}
                  />
                </label>
                <button className={css.primary}>
                  {state.setup ? "创建管理员" : "登录或激活"}
                </button>
              </fieldset>
            </form>
          </section>
        )}
        {state?.name && (
          <section>
            <fieldset disabled={busy}>
              <div className={css.bar}>
                <strong>
                  {state.name} · {state.admin ? "律所管理员" : "律所成员"}
                </strong>
                <select
                  aria-label="选择资料库"
                  value={room}
                  onChange={(e) => {
                    sessionStorage.setItem(rid, e.target.value);
                    location.reload();
                  }}
                >
                  <option value="">我的私人资料库</option>
                  {state.rooms.map((r) => (
                    <option value={r.id} key={r.id}>
                      {r.label} · {labels[r.role]}
                      {r.case_id ? ` · #${r.case_id}` : ""}
                    </option>
                  ))}
                </select>
                <button
                  onClick={() =>
                    run(async () => {
                      try {
                        await post("logout", {});
                      } finally {
                        exit();
                      }
                    })
                  }
                >
                  退出账号
                </button>
              </div>
              {chosen && (
                <p>
                  此处的文件、模板、提示词及已保存历史对本团队空间的全部成员可见。
                  {chosen.role === "viewer"
                    ? "你可查阅及本地整理资料。"
                    : "请勿放入私人资料。"}
                </p>
              )}
              <details>
                <summary>修改密码</summary>
                <label>
                  原密码{" "}
                  <input
                    type="password"
                    value={current}
                    onChange={(e) => old(e.target.value)}
                  />
                </label>
                <label>
                  新密码{" "}
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => pass(e.target.value)}
                  />
                </label>
                <button
                  disabled={!current || password.length < 12}
                  onClick={() =>
                    run(async () => {
                      await post("password", { current, password });
                      exit();
                    })
                  }
                >
                  更新并退出所有设备
                </button>
              </details>
              {state.admin && (
                <details>
                  <summary>成员、空间与权限管理</summary>
                  {!room && localStorage.getItem("lexflow.studio.v1") && (
                    <button
                      onClick={() => {
                        if (
                          window.confirm(
                            "将此浏览器的旧资料库迁移到空的管理员私人库？原个人模式入口会失效。",
                          )
                        )
                          run(async () => {
                            await api("/firm/adopt", {
                              method: "POST",
                              headers: {
                                "X-Studio-Key":
                                  localStorage.getItem("lexflow.studio.v1") ||
                                  "",
                              },
                            });
                            localStorage.removeItem("lexflow.studio.v1");
                            location.reload();
                          });
                      }}
                    >
                      迁移旧个人资料库
                    </button>
                  )}
                  <p>
                    成员默认仅有私人资料库。团队空间的关联案件只开放已复核资料和可用历史。协作编辑可上传、修改、调用已配置的模型、保存历史和导出。删除、清空和共享模板管理由管理员负责。
                  </p>
                  <div className={css.grid}>
                    <section>
                      <h3>邀请成员</h3>
                      <div className={css.bar}>
                        <input
                          placeholder="成员账号"
                          value={name === "admin" ? "" : name}
                          onChange={(e) => identify(e.target.value)}
                        />
                        <button
                          disabled={!name || name === "admin"}
                          onClick={() => manage("invite", { name })}
                        >
                          生成激活码
                        </button>
                      </div>
                      {code && (
                        <div role="status">
                          请通过安全渠道交给成员，24
                          小时内有效，离开后不再显示。<pre>{code}</pre>
                          <button onClick={() => show("")}>隐藏激活码</button>
                        </div>
                      )}
                      {state.members.map((x) => (
                        <div className={css.row} key={x.name}>
                          {x.name} {x.pending ? "待激活" : "已激活"}
                          <button
                            onClick={() =>
                              manage(x.active ? "disable" : "enable", {
                                name: x.name,
                              })
                            }
                          >
                            {x.active ? "停用" : "重新启用"}
                          </button>
                          <button
                            onClick={() => manage("reset", { name: x.name })}
                          >
                            重置登录
                          </button>
                        </div>
                      ))}
                    </section>
                    <section>
                      <h3>创建团队空间</h3>
                      <div className={css.bar}>
                        <input
                          placeholder="团队空间名称"
                          value={label}
                          onChange={(e) => title(e.target.value)}
                        />
                        <select
                          aria-label="团队关联案件"
                          value={cid}
                          onChange={(e) => bind(+e.target.value)}
                        >
                          <option value={0}>不关联案件</option>
                          {cases.map((c) => (
                            <option key={c.id} value={c.id}>
                              #{c.id} {c.title}
                            </option>
                          ))}
                        </select>
                        <button
                          disabled={!label.trim()}
                          onClick={() =>
                            manage("room", { label, case_id: cid || null })
                          }
                        >
                          创建团队空间
                        </button>
                      </div>
                      <h3>分配权限</h3>
                      <div className={css.bar}>
                        <select
                          aria-label="授权成员"
                          value={member}
                          onChange={(e) => choose(e.target.value)}
                        >
                          <option value="">选择成员</option>
                          {state.members.map((x) => (
                            <option key={x.name}>{x.name}</option>
                          ))}
                        </select>
                        <select
                          aria-label="授权空间"
                          value={target}
                          onChange={(e) => assign(e.target.value)}
                        >
                          <option value="">选择空间</option>
                          {state.rooms.map((r) => (
                            <option value={r.id} key={r.id}>
                              {r.label}
                            </option>
                          ))}
                        </select>
                        <select
                          aria-label="权限级别"
                          value={role}
                          onChange={(e) => access(e.target.value)}
                        >
                          <option value="viewer">只读</option>
                          <option value="editor">协作编辑</option>
                        </select>
                        <button
                          disabled={!target || !member}
                          onClick={() =>
                            manage("grant", {
                              name: member,
                              room: target,
                              role,
                            })
                          }
                        >
                          保存授权
                        </button>
                      </div>
                      {state.grants.map((g) => (
                        <div className={css.row} key={g.member + g.room}>
                          {g.member} ·{" "}
                          {state.rooms.find((r) => r.id === g.room)?.label} ·{" "}
                          {labels[g.role]}
                          <button
                            onClick={() =>
                              manage("revoke", { name: g.member, room: g.room })
                            }
                          >
                            撤销授权
                          </button>
                        </div>
                      ))}
                    </section>
                  </div>
                  <details>
                    <summary>最近 100 条操作记录</summary>
                    <button onClick={() => run(refresh)}>刷新记录</button>
                    {state.events.map((e, i) => (
                      <p key={i}>
                        {new Date(e.at).toLocaleString()} · {e.actor} ·{" "}
                        {e.action} ·{" "}
                        {state.rooms.find((r) => r.id === e.target)?.label ||
                          e.target}
                      </p>
                    ))}
                  </details>
                </details>
              )}
            </fieldset>
          </section>
        )}
      </div>
      {state?.name &&
        children({
          enabled: true,
          admin: state.admin,
          room,
          role: chosen?.role || "private",
        })}
    </>
  );
}
