import { useCallback, useEffect, useMemo, useState } from 'react';
import { BadgeCheck, Download, FileKey2, KeyRound, SearchCheck, ShieldAlert, ShieldCheck } from 'lucide-react';
import { getJSON, postJSON } from '../../api';
import { Badge, Bullets, CheckRow, CodeBlock, Empty, ErrorBox, Fold, Kv, Loading, Notice, Panel, downloadJSON, parseError, V3Header } from './shared';

interface KeyMeta {
  key_id: string;
  algorithm: string;
  fingerprint: string;
  created_at: string;
  revoked: boolean;
  not_after?: string | null;
  revoked_at?: string | null;
  revocation_reason?: string | null;
}

interface RunLite {
  id: string;
  goal_id: string;
  goal_short_title?: string;
  classification?: string;
  created_at?: string;
}

interface VerifyResult {
  schema: string;
  classification: string;
  verified: boolean;
  reasons: string[];
  checks: { name: string; passed: boolean; detail: string }[];
  revalidated?: boolean;
  artifact_digest?: string;
  artifact_schema?: string;
  goal_id?: string | null;
  verified_at?: string;
  verifier?: string;
  does_not_trust_planner?: boolean;
  derived?: {
    all_cases_ok?: boolean;
    suite_counts?: Record<string, number>;
    case_failures?: unknown[];
    latent_ops?: string[];
    surface_verified?: number;
    distinct_components?: string[];
  };
  limitations?: string[];
  signature_valid?: boolean;
  key_source?: string;
  signature_metadata?: {
    key_id?: string;
    key_fingerprint?: string;
    algorithm?: string;
    issued_at?: string;
    expires_at?: string | null;
    manifest_schema?: string;
    note?: string;
  };
  document_type?: string;
  signature_checked?: boolean;
  authenticity?: string;
  verifier_version?: string;
  non_claims?: string[];
}

interface SignResponse {
  ok: boolean;
  envelope: Record<string, unknown>;
  verification: VerifyResult;
}

interface ReproBundle {
  schema: string;
  mori_version: string;
  base_repro_bundle?: {
    generated_from?: Record<string, unknown>;
    reproducibility?: Record<string, unknown>;
    commands?: Record<string, string>;
    environment?: Record<string, unknown>;
    certificate?: Record<string, unknown>;
  };
  signed_certificate?: Record<string, unknown>;
  verification?: Record<string, unknown>;
  limitations?: string[];
}

const CLASS_TONE: Record<string, 'ok' | 'warn' | 'bad' | 'info' | 'neutral'> = {
  VERIFIED: 'ok',
  VERIFIED_WITH_LIMITATIONS: 'ok',
  INSUFFICIENT_EVIDENCE: 'warn',
  REJECTED: 'bad',
  EXPIRED_OR_VERSION_MISMATCH: 'warn',
};

export default function CertificateExplorer() {
  const [keys, setKeys] = useState<KeyMeta[]>([]);
  const [keyDir, setKeyDir] = useState('');
  const [runs, setRuns] = useState<RunLite[]>([]);
  const [bootError, setBootError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [newKeyId, setNewKeyId] = useState('local-operator-key');
  const [keySelect, setKeySelect] = useState('');
  const [pubPem, setPubPem] = useState<{ keyId: string; pem: string } | null>(null);
  const [expiryKey, setExpiryKey] = useState('');
  const [expiryValue, setExpiryValue] = useState('');

  const [runId, setRunId] = useState('');
  const [expiresAt, setExpiresAt] = useState('');
  const [signed, setSigned] = useState<SignResponse | null>(null);
  const [bundle, setBundle] = useState<ReproBundle | null>(null);
  const [bundleRun, setBundleRun] = useState('');

  const [verifyText, setVerifyText] = useState('');
  const [requireSignature, setRequireSignature] = useState(true);
  const [revalidate, setRevalidate] = useState(false);
  const [verifyResult, setVerifyResult] = useState<VerifyResult | null>(null);

  const load = useCallback(async () => {
    try {
      const [k, r] = await Promise.all([
        getJSON<{ key_dir: string; keys: KeyMeta[]; note: string }>('/api/v3/keys'),
        getJSON<{ runs: RunLite[] }>('/api/runs?limit=30'),
      ]);
      setKeys(k.keys || []);
      setKeyDir(k.key_dir);
      setRuns(r.runs || []);
      setBootError(null);
      const active = (k.keys || []).filter((x) => !x.revoked);
      setKeySelect((prev) => (prev && active.some((x) => x.key_id === prev) ? prev : active[0]?.key_id || ''));
      setExpiryKey((prev) => (prev && (k.keys || []).some((x) => x.key_id === prev) ? prev : k.keys?.[0]?.key_id || ''));
      const defaultRun = (r.runs || []).find((x) => x.classification === 'composed') || (r.runs || [])[0];
      setRunId((prev) => prev || defaultRun?.id || '');
    } catch (err) {
      setBootError(parseError(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const activeKeys = useMemo(() => keys.filter((k) => !k.revoked), [keys]);

  const fail = (err: unknown) => setActionError(parseError(err));
  const clearMessages = () => {
    setActionError(null);
    setNote(null);
  };

  const createKey = async () => {
    clearMessages();
    setBusy('create-key');
    try {
      const res = await postJSON<{ ok: boolean; key: KeyMeta }>('/api/v3/keys', { key_id: newKeyId });
      setNote(`Key ${res.key.key_id} created (${res.key.algorithm}, fingerprint ${res.key.fingerprint.slice(0, 16)}…).`);
      await load();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  };

  const viewPublic = async (keyId: string) => {
    clearMessages();
    try {
      const pem = await getJSONText(`/api/v3/keys/${encodeURIComponent(keyId)}/public`);
      setPubPem({ keyId, pem });
    } catch (err) {
      fail(err);
    }
  };

  const revokeKey = async (keyId: string) => {
    const reason = window.prompt(`Revocation reason for key ${keyId}:`, 'Key compromised in test');
    if (!reason) return;
    clearMessages();
    setBusy(`revoke-key:${keyId}`);
    try {
      await postJSON<{ ok: boolean; key: KeyMeta }>(`/api/v3/keys/${encodeURIComponent(keyId)}/revoke`, { reason });
      setNote(`Key ${keyId} revoked. Envelopes signed by it will now be rejected.`);
      await load();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  };

  const setExpiry = async (clear: boolean) => {
    if (!expiryKey) return;
    clearMessages();
    setBusy('expiry');
    try {
      let iso: string | null;
      if (clear) iso = null;
      else {
        if (!expiryValue) {
          setActionError('Choose an expiry timestamp first.');
          return;
        }
        iso = new Date(expiryValue).toISOString();
      }
      await postJSON(`/api/v3/keys/${encodeURIComponent(expiryKey)}/expiry`, { not_after: iso });
      setNote(iso ? `Expiry for ${expiryKey} set to ${iso}.` : `Expiry cleared for ${expiryKey}.`);
      await load();
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  };

  const signRun = async () => {
    clearMessages();
    if (!runId) {
      setActionError('Select a stored run to sign.');
      return;
    }
    setBusy('sign');
    setSigned(null);
    try {
      const body: Record<string, unknown> = { run_id: runId };
      if (keySelect) body.key_id = keySelect;
      if (expiresAt) body.expires_at = new Date(expiresAt).toISOString();
      const res = await postJSON<SignResponse>('/api/v3/certificates/sign', body);
      setSigned(res);
      setVerifyText(JSON.stringify(res.envelope, null, 2));
      setNote(`Signed ${runId} with key ${String((res.envelope.manifest as Record<string, unknown> | undefined)?.key_id ?? keySelect)}.`);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  };

  const loadBundle = async (id: string) => {
    clearMessages();
    if (!id) return;
    setBusy('bundle');
    setBundle(null);
    try {
      const b = await getJSON<ReproBundle>(`/api/v3/certificates/reproduction-bundle/${encodeURIComponent(id)}`);
      setBundle(b);
      setBundleRun(id);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  };

  const verify = async () => {
    clearMessages();
    let doc: unknown;
    try {
      doc = JSON.parse(verifyText);
    } catch (err) {
      setActionError(`Invalid JSON: ${parseError(err)}`);
      return;
    }
    setBusy('verify');
    try {
      const res = await postJSON<VerifyResult>('/api/v3/certificates/verify', {
        document: doc,
        require_signature: requireSignature,
        revalidate,
      });
      setVerifyResult(res);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(null);
    }
  };

  const verification = verifyResult || signed?.verification || null;

  return (
    <div className="page-shell v3-page">
      <V3Header
        kicker="MORI 3.0 · Certificate Explorer"
        title={
          <>
            A certificate is portable evidence,
            <br />
            <em>verified independently — signatures included.</em>
          </>
        }
        lede="Hash digests seal certificate contents; Ed25519 signatures over a signed manifest establish who signed it. Key revocation and expiry are enforced, and unsigned legacy artifacts are never mistaken for signed ones."
      />

      {bootError && <ErrorBox message={bootError} onRetry={() => void load()} />}
      {actionError && <ErrorBox message={actionError} />}
      {note && <Notice tone="ok">{note}</Notice>}

      <div className="v3-stack" style={{ marginTop: 14 }}>
        <div className="v3-grid v3-grid--2">
          <Panel
            title="Signing keys"
            subtitle={`Managed locally in ${keyDir || 'the configured key directory'}. Private keys are never returned by the API.`}
          >
            <div className="v3-card-list">
              {keys.length === 0 ? (
                <Empty title="No signing keys yet.">Create a key to sign certificates. Keys are Ed25519 and stored with restrictive file permissions.</Empty>
              ) : (
                keys.map((k) => (
                  <div key={k.key_id} className="v3-item">
                    <div className="v3-item__head">
                      <span className="v3-item__title">
                        <KeyRound size={14} style={{ verticalAlign: -2, marginRight: 4 }} />
                        {k.key_id}
                      </span>
                      <div className="v3-item__meta">
                        <Badge tone={k.revoked ? 'bad' : 'ok'}>{k.revoked ? 'revoked' : 'active'}</Badge>
                        {k.not_after && <Badge tone="warn">expires {k.not_after}</Badge>}
                      </div>
                    </div>
                    <Kv
                      items={[
                        { label: 'Algorithm', value: k.algorithm },
                        { label: 'Fingerprint', value: <span className="v3-mono">{k.fingerprint}</span> },
                        { label: 'Created', value: k.created_at },
                        { label: 'Revoked reason', value: k.revocation_reason || '—' },
                      ]}
                    />
                    <div className="v3-actions">
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => void viewPublic(k.key_id)}>
                        <FileKey2 size={13} /> Public PEM
                      </button>
                      {!k.revoked && (
                        <button type="button" className="btn btn--ghost btn--sm" onClick={() => void revokeKey(k.key_id)} disabled={busy !== null}>
                          Revoke key
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
            <hr className="v3-divider" />
            <div className="v3-form-row">
              <div className="v3-field">
                <label htmlFor="v3-new-key">New key id</label>
                <input id="v3-new-key" className="v3-input" value={newKeyId} onChange={(e) => setNewKeyId(e.target.value)} />
              </div>
              <button type="button" className="btn btn--primary btn--sm" onClick={() => void createKey()} disabled={busy !== null || !newKeyId.trim()}>
                {busy === 'create-key' ? <Loading label="Generating…" /> : <><KeyRound size={14} /> Create Ed25519 key</>}
              </button>
            </div>
            {pubPem && (
              <Fold summary={`Public key PEM · ${pubPem.keyId}`} defaultOpen>
                <p className="v3-small">This is public material only and can be shared for out-of-band signature verification.</p>
                <CodeBlock value={pubPem.pem} maxHeight={160} />
              </Fold>
            )}
            {keys.length > 0 && (
              <Fold summary="Set or clear key expiry">
                <div className="v3-form-row">
                  <div className="v3-field v3-field--narrow">
                    <label htmlFor="v3-expiry-key">Key</label>
                    <select id="v3-expiry-key" className="v3-select" value={expiryKey} onChange={(e) => setExpiryKey(e.target.value)}>
                      {keys.map((k) => (
                        <option key={k.key_id} value={k.key_id}>
                          {k.key_id}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="v3-field">
                    <label htmlFor="v3-expiry-value">Expires at (local time)</label>
                    <input id="v3-expiry-value" type="datetime-local" className="v3-input" value={expiryValue} onChange={(e) => setExpiryValue(e.target.value)} />
                  </div>
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => void setExpiry(false)} disabled={busy !== null}>
                    Set expiry
                  </button>
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => void setExpiry(true)} disabled={busy !== null}>
                    Clear expiry
                  </button>
                </div>
              </Fold>
            )}
          </Panel>

          <Panel title="Sign a stored run & reproduce it" subtitle="Signing requires a managed key; unknown key ids are rejected, not auto-generated.">
            {runs.length === 0 ? (
              <Empty title="No stored runs available.">
                Run a goal in <a href="#/discovery-studio" style={{ textDecoration: 'underline' }}>Discovery Studio</a> first.
              </Empty>
            ) : (
              <>
                <div className="v3-form">
                  <div className="v3-field">
                    <label htmlFor="v3-sign-run">Run</label>
                    <select id="v3-sign-run" className="v3-select" value={runId} onChange={(e) => setRunId(e.target.value)}>
                      {runs.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.id} · {r.goal_id} · {r.classification}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="v3-form-row">
                    <div className="v3-field">
                      <label htmlFor="v3-sign-key">Signing key</label>
                      <select id="v3-sign-key" className="v3-select" value={keySelect} onChange={(e) => setKeySelect(e.target.value)}>
                        <option value="">mori-default</option>
                        {activeKeys.map((k) => (
                          <option key={k.key_id} value={k.key_id}>
                            {k.key_id}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="v3-field">
                      <label htmlFor="v3-sign-expiry">Envelope expiry (optional)</label>
                      <input id="v3-sign-expiry" type="datetime-local" className="v3-input" value={expiresAt} onChange={(e) => setExpiresAt(e.target.value)} />
                    </div>
                  </div>
                  <div className="v3-actions">
                    <button type="button" className="btn btn--primary btn--sm" onClick={() => void signRun()} disabled={busy !== null || !runId}>
                      {busy === 'sign' ? <Loading label="Signing…" /> : <><BadgeCheck size={14} /> Sign certificate</>}
                    </button>
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => void loadBundle(runId)} disabled={busy !== null || !runId}>
                      {busy === 'bundle' ? <Loading label="Building bundle…" /> : <><Download size={14} /> Reproduction bundle</>}
                    </button>
                  </div>
                </div>
                {signed && (
                  <div className="v3-stack" style={{ gap: 8 }}>
                    <div className="v3-statusline">
                      <Badge tone="ok">Envelope signed</Badge>
                      <Badge tone="info">{(signed.envelope.signature as Record<string, unknown> | undefined)?.algorithm as string}</Badge>
                      <span className="v3-mono">{String((signed.envelope.manifest as Record<string, unknown> | undefined)?.key_id ?? '')}</span>
                    </div>
                    <div className="v3-actions">
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON(`signed-certificate-${runId}.json`, signed.envelope)}>
                        <Download size={13} /> Download envelope JSON
                      </button>
                    </div>
                    <Fold summary="Signed envelope manifest" defaultOpen>
                      <CodeBlock value={signed.envelope.manifest} maxHeight={200} />
                    </Fold>
                  </div>
                )}
                {bundle && (
                  <div className="v3-stack" style={{ gap: 8 }}>
                    <hr className="v3-divider" />
                    <div className="v3-statusline">
                      <Badge tone="ok">{bundle.schema}</Badge>
                      <Badge tone="neutral">mori {bundle.mori_version}</Badge>
                      <Badge tone="info">run {bundleRun}</Badge>
                    </div>
                    <Kv
                      items={[
                        { label: 'Base reproducibility', value: String(bundle.base_repro_bundle?.reproducibility?.reproducible ?? '—') },
                        {
                          label: 'Fresh worker',
                          value: `PID ${String(bundle.base_repro_bundle?.reproducibility?.original_worker_pid ?? '—')} → ${String(bundle.base_repro_bundle?.reproducibility?.rerun_worker_pid ?? '—')}`,
                        },
                        { label: 'Base schema', value: String(bundle.base_repro_bundle?.certificate?.schema ?? '—') },
                        {
                          label: 'Standalone command',
                          value: <span className="v3-mono">{String((bundle.verification as Record<string, unknown> | undefined)?.standalone_cli ?? '—')}</span>,
                        },
                      ]}
                    />
                    <div className="v3-actions">
                      <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON(`reproduction-bundle-${bundleRun}.json`, bundle)}>
                        <Download size={13} /> Download reproduction bundle
                      </button>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        onClick={() => {
                          setVerifyText(JSON.stringify(bundle.signed_certificate || {}, null, 2));
                          setRequireSignature(true);
                          setNote('Signed certificate copied into verifier.');
                        }}
                      >
                        Load signed certificate into verifier
                      </button>
                    </div>
                    <Fold summary="Bundle details">
                      <CodeBlock value={bundle} maxHeight={280} />
                    </Fold>
                  </div>
                )}
              </>
            )}
          </Panel>
        </div>

        <Panel
          title="Verify a certificate document"
          subtitle="Paste a signed envelope or legacy hash-sealed artifact. Verification is performed server-side without trusting the planner."
          actions={<Badge tone="info">Ed25519 envelope · hash-sealed legacy artifact</Badge>}
        >
          <div className="v3-form">
            <div className="v3-field">
              <label htmlFor="v3-verify-json">Certificate document (JSON)</label>
              <textarea
                id="v3-verify-json"
                className="v3-textarea v3-textarea--code"
                value={verifyText}
                onChange={(e) => setVerifyText(e.target.value)}
                spellCheck={false}
                placeholder="Paste a mori.signed_certificate.v1 envelope or a legacy certificate artifact…"
                rows={10}
              />
            </div>
            <div className="v3-form-row">
              <label className="v3-checkbox">
                <input type="checkbox" checked={requireSignature} onChange={(e) => setRequireSignature(e.target.checked)} />
                Require a valid Ed25519 signature
              </label>
              <label className="v3-checkbox">
                <input type="checkbox" checked={revalidate} onChange={(e) => setRevalidate(e.target.checked)} />
                Re-validate embedded evidence instead of structural checks only
              </label>
              <button type="button" className="btn btn--primary btn--sm" onClick={() => void verify()} disabled={busy !== null || !verifyText.trim()}>
                {busy === 'verify' ? <Loading label="Verifying…" /> : <><SearchCheck size={14} /> Verify document</>}
              </button>
            </div>
            <Notice tone="warn">
              <strong>Authenticity note:</strong> a SHA-256 digest alone proves only content integrity, not who created a certificate.
              Signed envelopes add an Ed25519 signature and key fingerprint; trusting a key remains an out-of-band decision. Expired
              envelopes and revoked keys are rejected with explicit reasons.
            </Notice>
          </div>
        </Panel>

        {verification && (
          <Panel
            title="Verification result"
            subtitle={`${verification.schema || 'certificate verification'} · verified at ${verification.verified_at || '—'}`}
            actions={
              <Badge tone={CLASS_TONE[verification.classification] || 'neutral'}>
                {verification.classification}
              </Badge>
            }
          >
            <div className="v3-statusline">
              <Badge tone={verification.verified ? 'ok' : 'bad'}>
                {verification.verified ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}
                {verification.verified ? 'verified' : 'not verified'}
              </Badge>
              <Badge tone={verification.signature_valid ? 'ok' : verification.signature_checked ? 'bad' : 'warn'}>
                signature {verification.signature_valid ? 'valid' : verification.signature_checked ? 'invalid' : 'not checked'}
              </Badge>
              <Badge tone="neutral">document: {verification.document_type || 'unknown'}</Badge>
              <Badge tone="neutral">verifier {verification.verifier || verification.verifier_version || '—'}</Badge>
              {verification.authenticity && <Badge tone="info">{verification.authenticity}</Badge>}
            </div>
            {verification.reasons && verification.reasons.length > 0 && (
              <Notice tone={verification.verified ? 'info' : 'bad'}>
                <strong>Reasons</strong>
                <ul className="v3-bullets" style={{ marginTop: 5 }}>
                  {verification.reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </Notice>
            )}
            <div className="v3-grid v3-grid--2">
              <div className="v3-stack" style={{ gap: 6 }}>
                <div className="v3-label">Checks</div>
                <div>
                  {(verification.checks || []).map((c, i) => (
                    <CheckRow key={i} ok={c.passed}>
                      <strong>{c.name}</strong> — <span className="v3-muted">{c.detail}</span>
                    </CheckRow>
                  ))}
                </div>
              </div>
              <div className="v3-stack" style={{ gap: 8 }}>
                <Kv
                  items={[
                    { label: 'Goal', value: verification.goal_id || '—' },
                    { label: 'Artifact digest', value: <span className="v3-mono">{verification.artifact_digest || '—'}</span> },
                    { label: 'Key source', value: verification.key_source || '—' },
                    { label: 'Key id', value: verification.signature_metadata?.key_id || '—' },
                    { label: 'Key fingerprint', value: <span className="v3-mono">{verification.signature_metadata?.key_fingerprint || '—'}</span> },
                    { label: 'Algorithm', value: verification.signature_metadata?.algorithm || '—' },
                    { label: 'Issued at', value: verification.signature_metadata?.issued_at || '—' },
                    { label: 'Expires at', value: verification.signature_metadata?.expires_at || 'none' },
                    { label: 'Does not trust planner', value: String(verification.does_not_trust_planner ?? '—') },
                  ]}
                />
                {verification.derived && (
                  <Fold summary="Derived evidence summary">
                    <Kv
                      items={[
                        { label: 'All cases OK', value: String(verification.derived.all_cases_ok ?? '—') },
                        { label: 'Suites', value: Object.entries(verification.derived.suite_counts || {}).map(([k, v]) => `${k} ${v}`).join(' · ') || '—' },
                        { label: 'Distinct components', value: (verification.derived.distinct_components || []).join(', ') || '—' },
                        { label: 'Latent ops', value: (verification.derived.latent_ops || []).join(', ') || 'none' },
                        { label: 'Case failures', value: String((verification.derived.case_failures || []).length) },
                      ]}
                    />
                  </Fold>
                )}
              </div>
            </div>
            <div className="v3-actions">
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => downloadJSON('certificate-verification.json', verification)}>
                <Download size={13} /> Download verification report
              </button>
            </div>
            <Fold summary="Limitations & non-claims">
              <Bullets items={verification.limitations || []} />
              <Bullets items={verification.non_claims || []} />
            </Fold>
          </Panel>
        )}
      </div>
    </div>
  );
}

async function getJSONText(url: string): Promise<string> {
  const res = await fetch(url, { headers: { Accept: 'application/x-pem-file, text/plain' } });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data?.detail) detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return await res.text();
}
