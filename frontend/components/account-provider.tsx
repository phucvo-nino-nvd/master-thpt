'use client';

import { useAuth, useUser } from '@clerk/clerk-react';
import { redirect, usePathname, useSelectedLayoutSegment } from 'next/navigation';
import { createContext, useContext, useState } from 'react';
import { useLoad } from '@/lib/api';
import { Account, AccountUpdate, getAccount, MOCK_ACCOUNT, updateAccount } from '@/shared/api/client';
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
	settings: { remind: true, sound: true, minutes: 20 },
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

export function AccountProvider({ children }: Readonly<{ children: React.ReactNode }>) {
	const { user } = useUser();
	const { isSignedIn } = useAuth();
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
