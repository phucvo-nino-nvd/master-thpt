export default {
	async fetch(request, env) {
		const url = new URL(request.url);
		const path = url.pathname;
		if (path.startsWith('/api/')) {
			const target = new URL(env.API_PROXY_TARGET);
			target.pathname = path;
			target.search = url.search;
			const upstream = new Request(target, request);
			upstream.headers.delete('cookie');
			upstream.headers.delete('host');
			const result = await fetch(upstream, { redirect: 'manual', cache: 'no-store' });
			const response = new Response(result.body, result);
			response.headers.set('Cache-Control', 'private, no-store');
			return response;
		}
		if (path === '/knowledge_graph') {
			url.pathname = '/learning_path';
			return Response.redirect(url, 308);
		}
		const detail = path.match(/^\/(exams|history)\/[^/]+\/?$/);
		const auth = path.match(/^\/(sign-in|sign-up)\//);
		if (detail || auth) {
			const page = detail ? `/${detail[1]}/view` : `/${auth[1]}`;
			url.pathname = path.endsWith('.txt') ? page + '.txt' : page;
			return env.ASSETS.fetch(new Request(url, request));
		}
		return env.ASSETS.fetch(request);
	},
};
