'use client';

import { useUser } from '@clerk/clerk-react';
import { isAxiosError } from 'axios';
import { useRouter, useSearchParams } from 'next/navigation';
import { Fragment, useEffect, useState } from 'react';
import { AVATARS, MINUTE_OPTIONS, TimezoneSelect, avatarBg, deviceSubscription, disablePush, enablePush, initialsOf, useAccount, useStudentSignOut } from '@/components/account-provider';
import { BoltIcon, FlameIcon, PencilIcon } from '@/components/icons';
import page from '@/components/page.module.css';
import { Plans } from '@/components/plans';
import { useMounted } from '@/lib/api';
import { calendarToday, dayKey, weekdayIndex } from '@/lib/format';
import { Account, AccountUpdate, MOCK_ACCOUNT, resetQuest } from '@/shared/api/client';
import { getApiErrorMessage } from '@/shared/api/error-message';
import s from './profile.module.css';

const TABS = [
	['profile', 'Hồ sơ'],
	['plan', 'Gói học'],
	['settings', 'Cài đặt'],
] as const;
const LEVELS = ['#ECEDF2', '#FFD2C4', '#FF9F80', '#F2542D', '#C23B19'];
const WEEKS = 52;
const SAVED_FLASH_MS = 2200;
const TOGGLES = [
	['remind', 'Nhắc hạn nộp bài', 'Nhắc trước hạn 1 giờ với bài chưa nộp.'],
	['sound', 'Âm thanh khi trả lời', 'Tiếng "ting" khi đúng, "bụp" khi sai'],
] as const;
const EMPTY_PASSWORDS = { current: '', next: '', again: '' };

type Tab = (typeof TABS)[number][0];

const levelOf = (count: number) => (count === 0 ? 0 : count < 5 ? 1 : count < 10 ? 2 : count < 15 ? 3 : 4);

function DeviceNotifications({ userId }: { userId: string }) {
	const [subscribed, setSubscribed] = useState<boolean | null>(null);
	const [busy, setBusy] = useState(false);
	const [notice, setNotice] = useState('');
	const supported = !MOCK_ACCOUNT && typeof window !== 'undefined' && 'Notification' in window && 'serviceWorker' in navigator && 'PushManager' in window;

	useEffect(() => {
		if (supported) void deviceSubscription().then(sub => setSubscribed(!!sub)).catch(() => setNotice('Chưa kiểm tra được thông báo.'));
	}, [supported, userId]);

	async function togglePush() {
		if (busy || subscribed === null) return;
		setBusy(true);
		setNotice('');
		try {
			if (subscribed) {
				await disablePush();
				setSubscribed(false);
			} else if (await enablePush(userId)) {
				setSubscribed(true);
			} else {
				setNotice('Hãy cho phép thông báo trong trình duyệt.');
			}
		} catch (error) {
			const detail = isAxiosError(error) && error.response?.status === 422 ? error.response.data?.detail : null;
			const endpoint = Array.isArray(detail) && detail.find(item => item.loc?.at(-1) === 'endpoint')?.input;
			const provider = typeof endpoint === 'string' && URL.canParse?.(endpoint) ? new URL(endpoint).hostname : '';
			setNotice(provider ? `Không thể đăng ký qua ${provider}.` :
				typeof detail === 'string' ? detail : 'Chưa cập nhật được. Thử lại nhé.');
		} finally {
			setBusy(false);
		}
	}

	return (
		<div className={s.toggle}>
			<div>
				<div className={s.toggleTitle} id="device-notifications">Thông báo trên thiết bị này</div>
				{!supported ? <div className={s.toggleSub}>Trình duyệt chưa hỗ trợ thông báo.</div>
					: notice && <div className={s.toggleSub} role="status">{notice}</div>}
			</div>
			<button type="button" role="switch" aria-labelledby="device-notifications"
				aria-checked={!!subscribed} disabled={busy || subscribed === null}
				className={`${s.switch} ${subscribed ? s.on : ''}`} onClick={togglePush} />
		</div>
	);
}

function Heatmap({ account }: { account: Account }) {
	const counts = new Map(account.activity.map((day) => [day.date, day.count]));
	const today = calendarToday(account.settings.timezone);
	const start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - WEEKS * 7 - weekdayIndex(today));
	const days = Array.from({ length: WEEKS * 7 + weekdayIndex(today) + 1 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
	const months = Array.from({ length: WEEKS + 1 }, (_, week) => {
		const month = days[week * 7].getMonth();
		const fresh = week === 0 ? days[7].getMonth() === month : days[(week - 1) * 7].getMonth() !== month;
		return fresh ? `Th${month + 1}` : '';
	});

	let run = 0;
	let longest = 0;
	for (const day of days) {
		run = counts.get(dayKey(day)) ? run + 1 : 0;
		longest = Math.max(longest, run);
	}

	return (
		<div className={s.card}>
			<div className={s.heatHead}>
				{days.filter((day) => counts.get(dayKey(day))).length} ngày học trong 12 tháng qua
				<div className={s.heatStats}>
					<span>
						Chuỗi dài nhất <strong>{longest} ngày</strong>
					</span>
					<span>
						Hiện tại <strong>{account.streak} ngày</strong>
					</span>
				</div>
			</div>
			<div className={s.heat}>
				<span />
				<div className={s.months}>
					{months.map((label, i) => (
						<span key={i}>{label}</span>
					))}
				</div>
				<div className={s.days}>
					<span>T2</span>
					<span />
					<span>T4</span>
					<span />
					<span>T6</span>
					<span />
					<span>CN</span>
				</div>
				<div className={s.cells}>
					{days.map((day, i) => {
						const count = counts.get(dayKey(day)) ?? 0;
						return (
							<span
								key={i}
								className={i === days.length - 1 ? s.now : ''}
								title={`${count ? `${count} câu` : 'Không học'} · ${day.toLocaleDateString('vi-VN')}`}
								style={{ background: LEVELS[levelOf(count)] }}
							/>
						);
					})}
				</div>
			</div>
			<div className={s.scale}>
				Ít
				{LEVELS.map((color) => (
					<span key={color} style={{ background: color }} />
				))}
				Nhiều
			</div>
		</div>
	);
}

export default function ProfilePage() {
	const { account, name, save } = useAccount();
	const { user } = useUser();
	const signOut = useStudentSignOut();
	const router = useRouter();
	const restart = () => {
		if (window.confirm('Làm lại lộ trình từ đầu? Em sẽ làm lại bài xác định trình độ, lịch sử làm bài vẫn được giữ.')) void resetQuest().then(() => router.push('/learning_path'));
	};
	const mounted = useMounted();
	const requested = useSearchParams().get('tab');
	const tab = TABS.find(([key]) => key === requested)?.[0] ?? 'profile';
	const setTab = (key: Tab) => router.replace(`/profile?tab=${key}`, { scroll: false });
	const [draft, setDraft] = useState<{ name: string; avatar: number } | null>(null);
	const [passwords, setPasswords] = useState(EMPTY_PASSWORDS);
	const [passwordOpen, setPasswordOpen] = useState(false);
	const [saved, setSaved] = useState(false);
	const [error, setError] = useState('');
	const form = draft ?? { name: account.name || name, avatar: account.avatar };
	const pro = account.plan === 'pro';
	const joined = account.joined_at ? new Date(account.joined_at).toLocaleDateString('en-GB', { timeZone: account.settings.timezone, month: '2-digit', year: 'numeric' }) : null;

	useEffect(() => {
		if (!saved) return;
		const timer = setTimeout(() => setSaved(false), SAVED_FLASH_MS);
		return () => clearTimeout(timer);
	}, [saved]);

	const attempt = async (task: () => Promise<void>) => {
		setError('');
		try {
			await task();
		} catch (failure) {
			setError(getApiErrorMessage(failure, 'Chưa lưu được. Thử lại nha.'));
		}
	};

	const update = (patch: AccountUpdate) => attempt(() => save(patch));


	const saveProfile = () =>
		attempt(async () => {
			if (passwordOpen && (passwords.current || passwords.next)) {
				if (passwords.next !== passwords.again) throw new Error('Mật khẩu nhập lại chưa khớp.');
				if (!user) throw new Error('Cần đăng nhập để đổi mật khẩu.');
				await user.updatePassword({ currentPassword: passwords.current, newPassword: passwords.next });
			}
			await save({ name: form.name.trim(), avatar: form.avatar });
			setDraft(null);
			setPasswords(EMPTY_PASSWORDS);
			setPasswordOpen(false);
			setSaved(true);
		});

	return (
		<main className={`${page.main} ${s.main}`}>
			<div className={`${page.inner} ${s.inner}`}>
				<article className={s.hero}>
					<div className={s.banner} />
					<div className={s.heroBody}>
						<div className={s.avatarWrap}>
							<div className={s.avatar} style={{ background: avatarBg(form.avatar) }}>
								{initialsOf(form.name)}
							</div>
							<button type="button" className={s.edit} title="Đổi ảnh" onClick={() => setTab('profile')}>
								<PencilIcon />
							</button>
						</div>
						<div className={s.who}>
							<h1 className={s.name}>{form.name || name}</h1>
							<div className={s.joined}>{joined ? `Tham gia từ ${joined}` : 'Thành viên mới'}</div>
						</div>
						<div className={s.pills}>
							<span className={s.pill}>
								<FlameIcon size={18} />
								{account.streak}
							</span>
							<span className={`${s.pill} ${s.xp}`}>
								<BoltIcon size={16} />
								{account.xp.toLocaleString('vi-VN')} XP
							</span>
							<span className={`${s.pill} ${s.planPill} ${pro ? s.proPill : ''}`}>{pro ? 'PRO' : 'FREE'}</span>
						</div>
					</div>
				</article>

				<div className={s.tabs}>
					{TABS.map(([key, label]) => (
						<button key={key} type="button" className={tab === key ? s.on : ''} onClick={() => setTab(key)}>
							{label}
						</button>
					))}
				</div>

				{error && <div className={page.error}>{error}</div>}

				{tab === 'profile' && (
					<>
						<div className={s.card}>
							<div className={s.cardTitle}>Thông tin cá nhân</div>
							<div className={s.fields}>
								<label className={s.field}>
									Tên hiển thị
									<input className={s.input} value={form.name} maxLength={24} onChange={(event) => setDraft({ ...form, name: event.target.value })} />
								</label>
							</div>
							<div className={s.section}>Ảnh đại diện</div>
							<div className={s.avatars}>
								{AVATARS.map((_, i) => (
									<button key={i} type="button" title="Chọn màu" className={`${s.swatch} ${form.avatar === i ? s.on : ''}`} onClick={() => setDraft({ ...form, avatar: i })}>
										<span style={{ background: avatarBg(i) }}>{initialsOf(form.name)}</span>
									</button>
								))}
							</div>
							<div className={s.password}>
								<div className={s.who}>
									<div className={s.section}>Mật khẩu</div>
									<div className={s.dots}>••••••••</div>
								</div>
								<button type="button" className={s.small} onClick={() => setPasswordOpen(!passwordOpen)}>
									{passwordOpen ? 'HUỶ' : 'ĐỔI MẬT KHẨU'}
								</button>
							</div>
							{passwordOpen && (
								<div className={s.passwords}>
									<input className={s.input} type="password" placeholder="Mật khẩu hiện tại" value={passwords.current} onChange={(event) => setPasswords({ ...passwords, current: event.target.value })} />
									<input className={s.input} type="password" placeholder="Mật khẩu mới" value={passwords.next} onChange={(event) => setPasswords({ ...passwords, next: event.target.value })} />
									<input className={s.input} type="password" placeholder="Nhập lại mật khẩu mới" value={passwords.again} onChange={(event) => setPasswords({ ...passwords, again: event.target.value })} />
								</div>
							)}
							<div className={s.save}>
								{saved && <span className={s.savedNote}>Đã lưu ✓</span>}
								<button type="button" className={s.saveButton} onClick={saveProfile}>
									LƯU THAY ĐỔI
								</button>
							</div>
						</div>
						{mounted && <Heatmap account={account} />}
					</>
				)}

				{tab === 'plan' && <Plans run={attempt} />}

				{tab === 'settings' && (
					<>
						<div className={`${s.card} ${s.toggles}`}>
							<div className={s.toggle}>
								<div className={s.who}>
									<label className={s.toggleTitle} htmlFor="timezone">Khu vực và múi giờ</label>
									<div className={s.toggleSub}>Dùng cho lịch sử, hạn nộp, nhiệm vụ và chuỗi ngày học.</div>
								</div>
								<TimezoneSelect className={s.input} />
							</div>
							{TOGGLES.map(([key, title, sub]) => (
								<Fragment key={key}>
									<div className={s.toggle}>
										<div>
											<div className={s.toggleTitle}>{title}</div>
											<div className={s.toggleSub}>{sub}</div>
										</div>
										<button
											type="button"
											title={title}
											role="switch"
											aria-checked={account.settings[key]}
											className={`${s.switch} ${account.settings[key] ? s.on : ''}`}
											onClick={() => update({ settings: { [key]: !account.settings[key] } })}
										/>
									</div>
									{key === 'remind' && account.settings.remind && user && <DeviceNotifications key={user.id} userId={user.id} />}
								</Fragment>
							))}
						</div>
						<div className={s.card}>
							<div className={s.toggleTitle}>Thời gian học mỗi ngày</div>
							<div className={`${s.row} ${s.minutes}`}>
								{MINUTE_OPTIONS.map((minutes) => (
									<button
										key={minutes}
										type="button"
										className={`${s.option} ${account.settings.minutes === minutes ? s.green : ''}`}
										onClick={() => update({ settings: { minutes } })}
									>
										{minutes} phút
									</button>
								))}
							</div>
						</div>
						<div className={s.logout}>
							<div className={s.who}>
								<div className={s.toggleTitle}>Làm lại lộ trình</div>
								<div className={s.toggleSub}>Xếp lại trạm từ bài xác định trình độ. Lịch sử làm bài vẫn giữ nguyên.</div>
							</div>
							<button type="button" className={s.small} onClick={restart}>
								LÀM LẠI
							</button>
						</div>
						<div className={s.logout}>
							<div className={s.who}>
								<div className={s.toggleTitle}>Đăng xuất khỏi thiết bị này</div>
								<div className={s.toggleSub}>Tiến độ đã lưu trên tài khoản, đăng nhập lại là còn nguyên.</div>
							</div>
							<button type="button" className={s.logoutButton} onClick={signOut}>
								ĐĂNG XUẤT
							</button>
						</div>
					</>
				)}
			</div>
		</main>
	);
}
