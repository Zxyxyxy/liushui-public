"""Declarative Skill imports. Markdown is instruction text, never executable code."""
import json
import re
import yaml
from product_catalog import validate_skill


class UniqueLoader(yaml.SafeLoader):
    pass


def mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str) or key in result:
            raise ValueError('YAML 字段必须为文字且不能重复')
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)


def parse_document(data):
    raw, filename = data.get('content'), str(data.get('filename') or '')
    if not isinstance(raw, str) or not raw.strip() or len(raw.encode('utf-8')) > 150000:
        raise ValueError('文件为空或超过 150 KB')
    raw = raw.lstrip('\ufeff').replace('\r\n', '\n')
    warnings = []
    if filename.lower().endswith('.json'):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f'JSON 第 {exc.lineno} 行格式错误：{exc.msg}') from exc
        if not isinstance(parsed, dict) or parsed.get('schema_version', 1) != 1:
            raise ValueError('需要 schema_version 为 1 的流水 JSON 配置对象')
        format_name = '流水 JSON v1'
    elif filename.lower().endswith('.md'):
        front = {}
        body = raw
        if raw.startswith('---\n'):
            match = re.match(r'\A---\n(.*?)\n---(?:\n|$)(.*)\Z', raw, re.S)
            if not match:
                raise ValueError('YAML 头部缺少结束分隔符 ---')
            try:
                # Aliases add no value to small metadata and can create recursive graphs.
                if any(isinstance(t, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken)) for t in yaml.scan(match[1])):
                    raise ValueError('YAML 头部不支持锚点或别名')
                front = yaml.load(match[1], Loader=UniqueLoader)
            except yaml.YAMLError as exc:
                mark = getattr(exc, 'problem_mark', None)
                raise ValueError(f'YAML 头部格式错误{f"，第 {mark.line + 2} 行" if mark else ""}') from exc
            if not isinstance(front, dict):
                raise ValueError('YAML 头部须为对象')
            sid, description = front.get('name'), front.get('description')
            if not isinstance(sid, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', sid) or len(sid) > 64:
                raise ValueError('SKILL.md 的 name 须使用小写字母、数字及单连字符；流水当前要求 2—50 位且以字母开头')
            if not re.fullmatch(r'[a-z][a-z0-9-]{1,49}', sid):
                raise ValueError('流水当前的 Skill 英文代号须为 2—50 位且以小写字母开头，请调整 name')
            if not isinstance(description, str) or not description.strip() or len(description) > 1024:
                raise ValueError('description 必填，最多 1024 字')
            meta = front.get('metadata', {})
            if not isinstance(meta, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k,v in meta.items()):
                raise ValueError('metadata 必须为文字键值对')
            body = match[2]
            format_name = 'SKILL.md'
            if front.get('allowed-tools') or front.get('compatibility'):
                warnings.append('此文件声明了工具或环境要求；流水仅加载文字指令，不启用外部脚本、工具权限或资源目录。')
        else:
            sid, description, meta = data.get('id'), data.get('promise') or data.get('name'), {}
            if not isinstance(sid,str) or not isinstance(description,str) or not description.strip():
                raise ValueError('普通 Markdown 请填写英文代号、名称和用途')
            format_name = '普通 Markdown'
            warnings.append('文件没有标准 YAML 头部，使用填写的英文代号和用途。建议改用 SKILL.md 模板。')
        if not body.strip():
            raise ValueError('Markdown 正文不能为空')
        base = data.get('base') if isinstance(data.get('base'), dict) else {}
        scene = base.get('scene') or data.get('scene') or 'job'
        parsed = { 'id': sid, 'name': meta.get('liushui-name') or data.get('name') or sid,
            'promise': description, 'icon': '✨', 'scene': scene, 'scenes': [scene],
            'tags': [], 'good_for': [], 'needs': [], 'credits': 0, **base }
        parsed['id'] = sid
        if not base:
            parsed['promise'] = description[:300]
            if len(description) > 300:
                warnings.append('用途展示保留前 300 字；完整 description 已保留在执行指令中。')
        # Markdown does not define a business form. Supply one explicit user-input field.
        parsed['fields'] = [{'key':'goal','label':'你想完成什么','type':'textarea','required':True,'upload':True}]
        instructions = (str(description) + '\n\n' + body.strip())
        parsed['prompt'] = instructions.replace('{','{{').replace('}','}}') + '\n\n用户需求与材料：{goal}'
        warnings.append('MD 导入使用一个「用户需求与材料」输入框；多字段输入请使用完整 JSON 配置或高级编辑。')
    else:
        raise ValueError('支持 .md 或 .json 文件；当前不支持带脚本、引用文件的 ZIP Skill 包')
    if data.get('target_id') and parsed.get('id') != data['target_id']:
        raise ValueError('文件内的英文代号与当前 Skill 不一致，请使用对应文件；新增 Skill 请从列表上传')
    return validate_skill(parsed), warnings, format_name
