'use client';

import { useAuth, useClerk, useUser } from '@clerk/clerk-react';
import { redirect, usePathname, useSelectedLayoutSegment } from 'next/navigation';
import { createContext, useContext, useEffect, useState } from 'react';
import { useLoad } from '@/lib/api';
import { REGIONS, VIETNAM_TIMEZONE, regionText } from '@/lib/format';
import { readPending, writePending } from '@/lib/pending';
import { Account, AccountUpdate, getAccount, getPushKey, MOCK_ACCOUNT, subscribeDevice, unsubscribeDevice, updateAccount } from '@/shared/api/client';
import { CamelLoading } from './camel-loading';

export const MINUTE_OPTIONS = [10, 20, 30, 45];

export const AVATARS = [
	['#d9d7ff', '#A8DC2C'],
	['#FFB21E', '#F2542D'],
	['#4A48E8', '#14B866'],
	['#14B866', '#A8DC2C'],
	['#F2542D', '#4A48E8'],
	['#17183A', '#4A48E8'],
];

const NEW_ACCOUNT: Account = {
	role: 'student',
	name: '',
	grade: null,
	goal: null,
	avatar: 0,
	plan: 'free',
	joined_at: null,
	xp: 0,
	streak: 0,
	kept_today: false,
	week: Array(7).fill(false),
	daily: [],
	gains: [],
	activity: [],
	saved_exam_ids: [],
	settings: { remind: true, sound: true, minutes: 20, timezone: VIETNAM_TIMEZONE },
};

type AccountContextValue = {
	account: Account;
	loading: boolean;
	name: string;
	save: (patch: AccountUpdate) => Promise<void>;
	reload: () => void;
};

const AccountContext = createContext<AccountContextValue>({
	account: NEW_ACCOUNT,
	loading: true,
	name: '',
	save: async () => {},
	reload: () => {},
});

export const avatarBg = (index: number) => {
	const [from, to] = AVATARS[index] ?? AVATARS[0];
	return `linear-gradient(135deg, ${from}, ${to})`;
};

export const initialsOf = (name: string) =>
	(name.trim().split(/\s+/).map((word) => word[0]).join('').slice(-2) || '?').toUpperCase();

const PUSH_OWNER = 'push-owner';

export async function deviceSubscription() {
	if (!('serviceWorker' in navigator) || !('PushManager' in window)) return null;
	const registration = await navigator.serviceWorker.getRegistration('/');
	return registration?.pushManager.getSubscription() ?? null;
}

export async function deviceReminders(userId: string): Promise<number[]> {
	if (!userId || readPending(PUSH_OWNER) !== userId || !('caches' in window)) return [];
	const device = (await deviceSubscription())?.toJSON().keys?.p256dh;
	if (!device) return [];
	const response = await caches.match('/api/push/sw.js?device=' + device, { cacheName: 'deadline-reminders' });
	return response ? response.json() : [];
}

export async function disablePush() {
	const subscription = await deviceSubscription();
	if (subscription) {
		await subscription.unsubscribe();
		await unsubscribeDevice(subscription.endpoint).catch(() => {});
	}
	localStorage.removeItem(PUSH_OWNER);
	if ('caches' in window) await caches.delete('deadline-reminders').catch(() => {});
}

export async function enablePush(userId: string) {
	if (await Notification.requestPermission() !== 'granted') return false;
	const { public_key } = await getPushKey();
	await navigator.serviceWorker.register('/api/push/sw.js', { scope: '/' });
	const registration = await navigator.serviceWorker.ready;
	const subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: public_key });
	try {
		writePending(PUSH_OWNER, userId);
		await subscribeDevice(subscription.endpoint);
		return true;
	} catch (error) {
		await subscription.unsubscribe();
		localStorage.removeItem(PUSH_OWNER);
		throw error;
	}
}

export function useStudentSignOut() {
	const { signOut } = useClerk();
	return async () => {
		if (readPending(PUSH_OWNER)) await disablePush().catch(() => {});
		await signOut({ redirectUrl: '/onboarding' });
	};
}

export function AccountProvider({ children }: Readonly<{ children: React.ReactNode }>) {
	const { user } = useUser();
	const { isLoaded, isSignedIn, userId } = useAuth();
	useEffect(() => {
		const owner = readPending<string>(PUSH_OWNER);
		if (isLoaded && owner && owner !== userId) void disablePush().catch(() => {});
	}, [isLoaded, userId]);
	const section = useSelectedLayoutSegment();
	const path = usePathname();
	const [version, setVersion] = useState(0);
	const { data: account, setData, loading, error } = useLoad(
		() => isSignedIn || MOCK_ACCOUNT ? getAccount() : Promise.resolve(NEW_ACCOUNT), NEW_ACCOUNT, [version],
	);

	const value: AccountContextValue = {
		account,
		loading,
		name: account.name || user?.fullName || 'bạn',
		save: async (patch) => setData(await updateAccount(patch)),
		reload: () => setVersion((v) => v + 1),
	};

	if (section === 'teacher' || section === '(common)') {
		if (loading) return <CamelLoading title="Đang tải hồ sơ…" />;
		if (!MOCK_ACCOUNT && !isSignedIn && !path.startsWith('/exams/')) {
			if (path === '/classes') {
				const code = new URLSearchParams(window.location.search).get('code') ?? '';
				const target = /^[A-Za-z0-9]{6}$/.test(code) ? `/classes?code=${code}` : '/classes';
				redirect(`/sign-in?redirect_url=${encodeURIComponent(target)}`);
			}
			redirect('/onboarding');
		}
		if (error && account === NEW_ACCOUNT) return <CamelLoading title="Không tải được hồ sơ."><button onClick={value.reload}>Thử lại</button></CamelLoading>;
		if (!MOCK_ACCOUNT && section === 'teacher' && account.role !== 'teacher') redirect('/today');
		if (!MOCK_ACCOUNT && section === '(common)' && account.role === 'teacher') redirect('/teacher');
	}

	return <AccountContext.Provider value={value}>{children}</AccountContext.Provider>;
}

export const useAccount = () => useContext(AccountContext);

export function TimezoneSelect({ className }: { className?: string }) {
	const { account, save } = useAccount();
	const [saving, setSaving] = useState(false);
	const [error, setError] = useState(false);
	const zone = account.settings.timezone ?? VIETNAM_TIMEZONE;

	return (
		<>
			<select id="timezone" className={className} value={zone} aria-disabled={saving}
				onChange={async event => {
					if (saving) return;
					setSaving(true);
					setError(false);
					try {
						await save({ settings: { timezone: event.target.value } });
					} catch {
						setError(true);
					} finally {
						setSaving(false);
					}
				}}>
				{!REGIONS[zone] && <option value={zone}>{zone}</option>}
				{Object.keys(REGIONS).map(timeZone => <option key={timeZone} value={timeZone}>{regionText(timeZone)}</option>)}
			</select>
			{error && <span role="alert">Chưa lưu được múi giờ. Vui lòng thử lại.</span>}
		</>
	);
}
