import { SignUp } from '@clerk/nextjs';
import { AuthShell } from '@/components/auth-shell';

export default function SignUpPage() {
	return (
		<AuthShell title="Tạo tài khoản MASTER THPT" note="Dùng tài khoản này để đăng nhập vào lần sau.">
			<SignUp signInUrl="/sign-in" fallbackRedirectUrl="/onboarding?step=role" signInForceRedirectUrl="/" />
		</AuthShell>
	);
}
