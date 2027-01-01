import { SignUp } from '@/components/clerk-provider';
import { AuthShell } from '@/components/auth-shell';

export function generateStaticParams() {
	return [{ 'sign-up': [] }];
}

export default function SignUpPage() {
	return (
		<AuthShell title="Tạo tài khoản MASTER THPT" note="Dùng tài khoản này để đăng nhập vào lần sau.">
			<SignUp routing="path" path="/sign-up" signInUrl="/sign-in" fallbackRedirectUrl="/onboarding?step=role" signInForceRedirectUrl="/" />
		</AuthShell>
	);
}
