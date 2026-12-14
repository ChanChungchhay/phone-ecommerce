import { useId, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowLeft, ArrowRight, BadgeCheck, Boxes, Eye, EyeOff, Heart, History, KeyRound, MailCheck, Package, ShieldCheck, Store, Timer } from 'lucide-react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { nextPath, staffHome } from './access';
import { api, isEmployee, type Session } from './api';
import { useStore } from './store';
import { ErrorBox, Field, PageTitle } from './ui';
import './auth.css';

type Point = { icon: ReactNode; text: string };

/** Two-part sign-in layout: what the account is for on one side, the form on the other. */
function AuthLayout({ variant, eyebrow, heading, intro, points, footer, children }: {
  variant: 'customer' | 'staff'; eyebrow: string; heading: string; intro: string; points: Point[]; footer?: ReactNode; children: ReactNode;
}) {
  return <section className="wrap page auth-page">
    <div className="auth-shell" data-variant={variant}>
      <aside className="auth-aside">
        <p className="auth-eyebrow">{variant === 'staff' ? <Store size={16} /> : <ShieldCheck size={16} />}{eyebrow}</p>
        <h2>{heading}</h2>
        <p>{intro}</p>
        <ul className="auth-points">{points.map((point) => <li key={point.text}>{point.icon}<span>{point.text}</span></li>)}</ul>
        {footer && <div className="auth-aside-footer">{footer}</div>}
      </aside>
      <div className="auth-main">{children}</div>
    </div>
  </section>;
}

/** Password input with a show/hide switch. New passwords get the rules the server checks. */
export function PasswordField({ label, autoComplete, rules = false, name = 'password' }: { label: string; autoComplete: 'current-password' | 'new-password'; rules?: boolean; name?: string }) {
  const { tr } = useStore();
  const [shown, setShown] = useState(false);
  const id = useId();
  return <div className="field">
    <label className="field-label" htmlFor={id}>{label}</label>
    <div className="password-input">
      <input id={id} name={name} type={shown ? 'text' : 'password'} required maxLength={128} autoComplete={autoComplete} aria-describedby={rules ? id + '-rules' : undefined} />
      <button type="button" className="icon-button" aria-pressed={shown} aria-label={shown ? tr('Hide password', 'លាក់ពាក្យសម្ងាត់') : tr('Show password', 'បង្ហាញពាក្យសម្ងាត់')} onClick={() => setShown((value) => !value)}>
        {shown ? <EyeOff size={18} /> : <Eye size={18} />}
      </button>
    </div>
    {rules && <small className="field-hint" id={id + '-rules'}>{tr('At least 8 characters. Not only numbers, and not a common password.', 'យ៉ាងហោចណាស់ ៨ តួអក្សរ។ មិនមែនលេខសុទ្ធ និងមិនមែនពាក្យសម្ងាត់ទូទៅ។')}</small>}
  </div>;
}

type Mode = 'login' | 'register' | 'recover';

/** Customer sign-in, registration and password recovery, shown on My account when no one is signed in. */
export function CustomerSignIn() {
  const { setUser, setLang, tr } = useStore();
  const [params] = useSearchParams();
  const requested = params.get('mode');
  const [mode, setMode] = useState<Mode>(requested === 'register' || requested === 'recover' ? requested : 'login');
  const [sent, setSent] = useState(false);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const titles: Record<Mode, string> = { login: tr('Sign in', 'ចូលគណនី'), register: tr('Create account', 'បង្កើតគណនី'), recover: tr('Reset your password', 'កំណត់ពាក្យសម្ងាត់ឡើងវិញ') };
  function choose(next: Mode) { setMode(next); setProblem(''); setSent(false); }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setProblem('');
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    try {
      if (mode === 'recover') { await api('auth/recovery/', { json: fields }); setSent(true); return; }
      const result = await api<Session>('auth/' + mode + '/', { json: fields });
      setUser(result.user);
      if (result.user.language === 'en' || result.user.language === 'km') setLang(result.user.language);
      const next = nextPath(params.get('next'), 'customer');
      if (next) navigate(next);
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <AuthLayout variant="customer" eyebrow={tr('Your SMCS account', 'គណនី SMCS របស់អ្នក')}
    heading={tr('Everything about your phones, in one place', 'អ្វីៗទាំងអស់អំពីទូរសព្ទរបស់អ្នក នៅកន្លែងតែមួយ')}
    intro={tr('Sign in to check out faster and follow every order.', 'ចូលគណនី ដើម្បីទូទាត់បានលឿន និងតាមដានការបញ្ជាទិញនីមួយៗ។')}
    points={[
      { icon: <Package size={18} />, text: tr('Track orders, delivery and pickup', 'តាមដានការបញ្ជាទិញ ការដឹកជញ្ជូន និងការមកយក') },
      { icon: <BadgeCheck size={18} />, text: tr('Warranty records for every device', 'កំណត់ត្រាធានាសម្រាប់ឧបករណ៍នីមួយៗ') },
      { icon: <Heart size={18} />, text: tr('Saved addresses and wishlist', 'អាសយដ្ឋាន និងបញ្ជីចំណូលចិត្តដែលបានរក្សាទុក') },
    ]}
    footer={<Link className="subtle-link" to="/staff/sign-in">{tr('Shop staff? Use staff sign-in', 'បុគ្គលិកហាង? ចូលសម្រាប់បុគ្គលិក')}<ArrowRight size={15} /></Link>}>
    {mode !== 'recover' && <div className="auth-switch" role="group" aria-label={tr('Account access', 'ការចូលប្រើគណនី')}>
      {(['login', 'register'] as const).map((key) => <button key={key} type="button" aria-pressed={mode === key} onClick={() => choose(key)}>{titles[key]}</button>)}
    </div>}
    <PageTitle detail={mode === 'recover' && !sent ? tr('Enter the email on your account. We will send a link to choose a new password.', 'បញ្ចូលអ៊ីមែលនៃគណនីរបស់អ្នក។ យើងនឹងផ្ញើតំណដើម្បីជ្រើសពាក្យសម្ងាត់ថ្មី។') : undefined}>{titles[mode]}</PageTitle>
    {sent ? <div className="auth-sent" role="status">
      <MailCheck size={28} />
      <p>{tr('If an account uses that email, a reset link is on its way. The link works once and expires after 30 minutes.', 'ប្រសិនបើមានគណនីប្រើអ៊ីមែលនោះ តំណកំណត់ឡើងវិញកំពុងផ្ញើទៅ។ តំណនេះប្រើបានតែម្តង ហើយផុតកំណត់ក្រោយ ៣០ នាទី។')}</p>
      <button type="button" className="button secondary" onClick={() => choose('login')}><ArrowLeft size={17} />{tr('Back to sign in', 'ត្រឡប់ទៅចូលគណនី')}</button>
    </div> : <form className="form-stack" onSubmit={submit} key={mode}>
      <ErrorBox>{problem}</ErrorBox>
      {mode === 'login' && <Field label={tr('Username or email', 'ឈ្មោះអ្នកប្រើ ឬអ៊ីមែល')}><input name="username" required maxLength={254} autoComplete="username" autoCapitalize="none" spellCheck={false} /></Field>}
      {mode === 'register' && <div className="field-group">
        <Field label={tr('First name', 'នាមខ្លួន')}><input name="first_name" maxLength={150} autoComplete="given-name" /></Field>
        <Field label={tr('Last name', 'នាមត្រកូល')}><input name="last_name" maxLength={150} autoComplete="family-name" /></Field>
      </div>}
      {mode === 'register' && <Field label={tr('Username', 'ឈ្មោះអ្នកប្រើ')}><input name="username" required maxLength={150} autoComplete="username" autoCapitalize="none" spellCheck={false} /></Field>}
      {mode !== 'login' && <Field label={tr('Email', 'អ៊ីមែល')}><input name="email" type="email" required maxLength={254} autoComplete="email" /></Field>}
      {mode !== 'recover' && <PasswordField label={tr('Password', 'ពាក្យសម្ងាត់')} autoComplete={mode === 'register' ? 'new-password' : 'current-password'} rules={mode === 'register'} />}
      {mode === 'login' && <button type="button" className="plain-button auth-forgot" onClick={() => choose('recover')}>{tr('Forgot password?', 'ភ្លេចពាក្យសម្ងាត់?')}</button>}
      <button className="button primary" disabled={busy}>{busy ? tr('Please wait…', 'សូមរង់ចាំ…') : mode === 'recover' ? tr('Send reset link', 'ផ្ញើតំណកំណត់ឡើងវិញ') : titles[mode]}<ArrowRight size={17} /></button>
      {mode === 'recover' && <button type="button" className="plain-button" onClick={() => choose('login')}><ArrowLeft size={16} />{tr('Back to sign in', 'ត្រឡប់ទៅចូលគណនី')}</button>}
    </form>}
  </AuthLayout>;
}

/** Staff sign-in for the POS and store admin. The server refuses customer accounts here. */
export function StaffSignIn() {
  const { user, session, setUser, setLang, tr } = useStore();
  const [params] = useSearchParams();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setProblem('');
    try {
      const result = await api<Session>('auth/login/', { json: { ...Object.fromEntries(new FormData(event.currentTarget)), staff: true } });
      setUser(result.user);
      if (result.user.language === 'en' || result.user.language === 'km') setLang(result.user.language);
      navigate(nextPath(params.get('next'), 'staff') ?? staffHome(result.user));
    } catch (error) { setProblem((error as Error).message); setBusy(false); }
  }
  async function signOut() {
    setBusy(true); setProblem('');
    try { await api('auth/logout/', { json: {} }); setUser(null); }
    catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  const layout = (children: ReactNode) => <AuthLayout variant="staff" eyebrow={tr('Shop workspace', 'កន្លែងធ្វើការរបស់ហាង')}
    heading={tr('Staff sign-in', 'ចូលសម្រាប់បុគ្គលិក')}
    intro={tr('For shop staff using the POS and store admin.', 'សម្រាប់បុគ្គលិកហាងដែលប្រើ POS និងផ្នែកគ្រប់គ្រងហាង។')}
    points={[
      { icon: <Boxes size={18} />, text: tr('You see only the tools your role allows', 'អ្នកឃើញតែឧបករណ៍ដែលតួនាទីរបស់អ្នកអនុញ្ញាត') },
      { icon: <History size={18} />, text: tr('Sign-ins and changes are recorded under your name', 'ការចូល និងការផ្លាស់ប្តូរត្រូវបានកត់ត្រាក្រោមឈ្មោះអ្នក') },
      { icon: <Timer size={18} />, text: tr('You are signed out after 30 minutes without activity', 'អ្នកនឹងត្រូវចាកចេញ ក្រោយ ៣០ នាទីដែលគ្មានសកម្មភាព') },
    ]}
    footer={<Link className="subtle-link" to="/account">{tr('Shopping with us? Customer sign-in', 'ទិញទំនិញជាមួយយើង? ចូលសម្រាប់អតិថិជន')}<ArrowRight size={15} /></Link>}>
    {children}
  </AuthLayout>;
  if (session) return layout(<p role="status">{tr('Loading session…', 'កំពុងផ្ទុក…')}</p>);
  if (user && isEmployee(user)) return layout(<div className="form-stack">
    <PageTitle detail={tr('Signed in as ', 'បានចូលជា ') + user.username}>{tr('You are signed in', 'អ្នកបានចូលរួចហើយ')}</PageTitle>
    <div className="button-row"><Link className="button primary" to={staffHome(user)}>{tr('Open workspace', 'បើកកន្លែងធ្វើការ')}<ArrowRight size={17} /></Link><button type="button" className="button secondary" onClick={() => void signOut()} disabled={busy}>{tr('Sign out', 'ចាកចេញ')}</button></div>
  </div>);
  if (user) return layout(<div className="form-stack">
    <PageTitle detail={tr('This device is signed in with a customer account. Sign out first, then sign in with your staff account.', 'ឧបករណ៍នេះបានចូលដោយគណនីអតិថិជន។ សូមចាកចេញជាមុនសិន រួចចូលដោយគណនីបុគ្គលិករបស់អ្នក។')}>{tr('Signed in as a customer', 'បានចូលជាអតិថិជន')}</PageTitle>
    <ErrorBox>{problem}</ErrorBox>
    <div className="button-row"><button type="button" className="button primary" onClick={() => void signOut()} disabled={busy}>{tr('Sign out', 'ចាកចេញ')}</button><Link className="button secondary" to="/account">{tr('My account', 'គណនីរបស់ខ្ញុំ')}</Link></div>
  </div>);
  return layout(<form className="form-stack" onSubmit={submit}>
    <PageTitle>{tr('Sign in to the workspace', 'ចូលកន្លែងធ្វើការ')}</PageTitle>
    <ErrorBox>{problem}</ErrorBox>
    <Field label={tr('Username or email', 'ឈ្មោះអ្នកប្រើ ឬអ៊ីមែល')}><input name="username" required maxLength={254} autoComplete="username" autoCapitalize="none" spellCheck={false} /></Field>
    <PasswordField label={tr('Password', 'ពាក្យសម្ងាត់')} autoComplete="current-password" />
    <button className="button primary" disabled={busy}>{busy ? tr('Signing in…', 'កំពុងចូល…') : tr('Sign in', 'ចូល')}<ArrowRight size={17} /></button>
    <p className="muted auth-note"><KeyRound size={15} />{tr('Forgot your password? Ask the shop owner to reset your access.', 'ភ្លេចពាក្យសម្ងាត់? សូមស្នើម្ចាស់ហាងឱ្យកំណត់ការចូលប្រើរបស់អ្នកឡើងវិញ។')}</p>
  </form>);
}

/** Opened from the reset email. The link details are in the URL fragment, which browsers do not send to servers. */
export function PasswordReset() {
  const { tr, setNotice } = useStore();
  const [params] = useSearchParams();
  const { hash } = useLocation();
  const fragment = new URLSearchParams(hash.slice(1));
  const credentials = fragment.has('uid') || fragment.has('token') ? fragment : params;
  const complete = !!credentials.get('uid') && !!credentials.get('token');
  const navigate = useNavigate();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setProblem(''); setBusy(true);
    try {
      await api('auth/reset/', { json: { ...Object.fromEntries(new FormData(event.currentTarget)), uid: credentials.get('uid'), token: credentials.get('token') } });
      setNotice(tr('Password updated. Sign in with your new password.', 'បានធ្វើបច្ចុប្បន្នភាពពាក្យសម្ងាត់។ សូមចូលជាមួយពាក្យសម្ងាត់ថ្មី។'));
      navigate('/account', { replace: true });
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <AuthLayout variant="customer" eyebrow={tr('Account security', 'សុវត្ថិភាពគណនី')}
    heading={tr('Choose a new password', 'ជ្រើសពាក្យសម្ងាត់ថ្មី')}
    intro={tr('After the change, every device signed in to this account is signed out.', 'ក្រោយការផ្លាស់ប្តូរ ឧបករណ៍ទាំងអស់ដែលបានចូលគណនីនេះនឹងត្រូវចាកចេញ។')}
    points={[
      { icon: <KeyRound size={18} />, text: tr('The link works once', 'តំណនេះប្រើបានតែម្តង') },
      { icon: <Timer size={18} />, text: tr('It expires 30 minutes after it was sent', 'វាផុតកំណត់ ៣០ នាទីក្រោយពេលផ្ញើ') },
    ]}>
    <PageTitle>{tr('Set a new password', 'កំណត់ពាក្យសម្ងាត់ថ្មី')}</PageTitle>
    {complete ? <form className="form-stack" onSubmit={submit}>
      <ErrorBox>{problem}</ErrorBox>
      <PasswordField label={tr('New password', 'ពាក្យសម្ងាត់ថ្មី')} autoComplete="new-password" rules />
      <button className="button primary" disabled={busy}>{busy ? tr('Saving…', 'កំពុងរក្សាទុក…') : tr('Update password', 'ធ្វើបច្ចុប្បន្នភាពពាក្យសម្ងាត់')}<ArrowRight size={17} /></button>
      {problem && <Link className="subtle-link" to="/account?mode=recover">{tr('Request a new link', 'ស្នើតំណថ្មី')}</Link>}
    </form> : <div className="form-stack">
      <ErrorBox>{tr('This reset link is incomplete. Open the link from the email again, or request a new one.', 'តំណកំណត់ឡើងវិញនេះមិនពេញលេញ។ សូមបើកតំណពីអ៊ីមែលម្តងទៀត ឬស្នើតំណថ្មី។')}</ErrorBox>
      <Link className="button secondary" to="/account?mode=recover">{tr('Request a new link', 'ស្នើតំណថ្មី')}</Link>
    </div>}
  </AuthLayout>;
}

/** Signed-in password change. This device stays signed in; the server signs out every other device. */
export function PasswordChange() {
  const { tr, setNotice } = useStore();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setProblem(''); setBusy(true);
    const form = event.currentTarget;
    const values = new FormData(form);
    try {
      await api('auth/password/', { json: { current_password: values.get('current_password'), new_password: values.get('password') } });
      form.reset();
      setNotice(tr('Password changed. Other devices were signed out.', 'បានប្តូរពាក្យសម្ងាត់។ ឧបករណ៍ផ្សេងទៀតត្រូវបានចាកចេញ។'));
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <form className="panel form-stack" onSubmit={submit}>
    <h2>{tr('Change password', 'ប្តូរពាក្យសម្ងាត់')}</h2>
    <ErrorBox>{problem}</ErrorBox>
    <PasswordField label={tr('Current password', 'ពាក្យសម្ងាត់បច្ចុប្បន្ន')} autoComplete="current-password" name="current_password" />
    <PasswordField label={tr('New password', 'ពាក្យសម្ងាត់ថ្មី')} autoComplete="new-password" rules />
    <button className="button primary" disabled={busy}>{busy ? tr('Saving…', 'កំពុងរក្សាទុក…') : tr('Change password', 'ប្តូរពាក្យសម្ងាត់')}</button>
  </form>;
}
