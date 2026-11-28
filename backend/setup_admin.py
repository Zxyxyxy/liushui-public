"""Create the first local administrator. Secrets stay in ignored private storage."""
import argparse
import getpass
import os
import secrets
from pathlib import Path
from db import _conn, init_db
import admin_api

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--email',default='local-admin@liushui.local')
    parser.add_argument('--generate',action='store_true')
    parser.add_argument('--user-id',help='为明确指定的现有用户初始化所有者，不修改密码')
    parser.add_argument('--migrate-legacy',action='store_true',help='把旧独立管理员迁移为统一用户账号')
    parser.add_argument('--link-legacy-admin-id',help='显式绑定旧管理员 ID 到 --user-id，保留用户原密码')
    args=parser.parse_args()
    init_db();admin_api.init_tables()
    if args.link_legacy_admin_id:
        if not args.user_id: parser.error('--link-legacy-admin-id 需要同时指定 --user-id')
        admin_api.link_legacy_admin(args.link_legacy_admin_id,args.user_id)
        print('旧管理权限已绑定到指定用户，请使用该用户原有密码登录。')
        raise SystemExit(0)
    if args.migrate_legacy:
        print('统一账号迁移完成：'+str(admin_api.migrate_legacy_admins())+' 个')
        raise SystemExit(0)
    with _conn() as c:
        if c.execute('SELECT 1 FROM administrators').fetchone():
            raise SystemExit('已有管理员。请通过管理端登录或请所有者添加账号。')
    if args.user_id:
        admin_api.bootstrap('', '', user_id=args.user_id)
        print('已为指定用户授予所有者权限。使用原有用户密码登录。')
        raise SystemExit(0)
    if args.generate:
        password=secrets.token_urlsafe(30)
        private=Path(__file__).parent/'private'
        private.mkdir(mode=0o700,exist_ok=True)
        path=private/'admin-login.txt'
        with open(path,'x',encoding='utf-8') as f:
            os.chmod(path,0o600)
            f.write('邮箱：'+args.email+'\n密码：'+password+'\n请妥善保管或删除此文件。\n')
    else:
        password=getpass.getpass('设置管理员密码（至少12位）：')
        path=None
    admin_api.bootstrap(args.email,password)
    print('管理员已创建。' + ('登录信息保存在 '+str(path) if path else ''))
