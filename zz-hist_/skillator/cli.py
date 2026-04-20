#!/usr/bin/env python3
# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
	docid:
	name: Skillator CLI
	description: >
		Command-line interface for Skillator skill management.
		Provides skill indexing, searching, and management with Sandstone integration.
	version: 0.0.1.0.0.0
	authority: filesystem
	security: seclvl2
	<(WT)>: -32
"""
# -*- coding: utf-8 -*-
import click
import os
import sys
import yaml
from pathlib import Path
from typing import Dict, List, Any

# =============================================================================
# SANDSTONE INTEGRATION
# =============================================================================

def get_glain_backend():
    """Get or initialize Glain backend for Sandstone."""
    try:
        from sandstone.backends.glain import GlainBackend
        return GlainBackend(
            db_path=os.path.expanduser("~/.gwen/workspace/glain.db"),
            embedding_model="all-MiniLM-L6-v2",
        )
    except ImportError:
        return None


def parse_skill_metadata(skill_dir: str) -> Dict[str, Any]:
    """Parse skill metadata from SKILL.md file."""
    skill_md_path = os.path.join(skill_dir, "SKILL.md")
    
    if not os.path.exists(skill_md_path):
        return {}
    
    try:
        with open(skill_md_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Parse YAML frontmatter if present
        metadata = {}
        if content.startswith('---'):
            yaml_end = content.find('---', 3)
            if yaml_end > 0:
                yaml_content = content[3:yaml_end]
                metadata = yaml.safe_load(yaml_content) or {}
        
        # Extract skill name from directory
        metadata['skill_name'] = os.path.basename(skill_dir)
        metadata['skill_path'] = skill_dir
        
        return metadata
    except Exception as e:
        print(f"Warning: Failed to parse {skill_md_path}: {e}")
        return {}


def index_skill_directory(skill_dir: str, backend) -> Dict[str, Any]:
    """Index a single skill directory to Glain."""
    metadata = parse_skill_metadata(skill_dir)
    if not metadata:
        return {"success": False, "reason": "No metadata found"}
    
    try:
        from sandstone import Skill
        
        # Read SKILL.md content
        skill_md_path = os.path.join(skill_dir, "SKILL.md")
        with open(skill_md_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        skill = Skill(
            id=metadata.get('skill_name', os.path.basename(skill_dir)),
            name=metadata.get('name', os.path.basename(skill_dir)),
            description=metadata.get('description', ''),
            version=metadata.get('version', '0.0.1'),
            capability=metadata.get('capability', metadata.get('description', '')),
            dependencies=metadata.get('dependencies', []),
            metadata={
                'skill_path': skill_dir,
                'xskillaber': True,
                'available': metadata.get('available', True),
                'author': metadata.get('author', ''),
            },
        )
        
        # Save to Glain
        import asyncio
        async def _save():
            await backend.initialize()
            await backend.save_skill(skill)
            await backend.close()
        
        asyncio.run(_save())
        
        return {
            "success": True,
            "skill_id": skill.id,
            "skill_name": skill.name,
        }
    except Exception as e:
        return {"success": False, "reason": str(e)}


# =============================================================================
# CLI COMMANDS
# =============================================================================

@click.group()
def cli():
    """Skillator - Skill management with Sandstone integration."""
    pass


@cli.group()
def skill():
    """Skill management commands."""
    pass


@skill.command('list')
@click.option('--path', '-p', default='/home/solubrew/.gwen/workspace/skills', help='Skills directory path')
@click.pass_context
def list_skills(ctx, path):
    """List all available skills."""
    skills_dir = Path(path)
    
    if not skills_dir.exists():
        click.echo(f"✗ Skills directory not found: {path}", err=True)
        sys.exit(1)
    
    skills = [d for d in skills_dir.iterdir() if d.is_dir() and (d / 'SKILL.md').exists()]
    
    if not skills:
        click.echo("No skills found.")
        return
    
    click.echo(f"\n{'ID':<20} {'Name':<30} {'Available':<10}")
    click.echo("-" * 70)
    for skill_dir in skills:
        metadata = parse_skill_metadata(str(skill_dir))
        skill_id = metadata.get('skill_name', skill_dir.name)
        skill_name = metadata.get('name', skill_dir.name)
        available = "✅" if metadata.get('available', True) else "❌"
        click.echo(f"{skill_id:<20} {skill_name[:28]:<30} {available:<10}")
    click.echo()


@skill.command('index')
@click.option('--path', '-p', default='/home/solubrew/.gwen/workspace/skills', help='Skills directory path')
@click.option('--dry-run', is_flag=True, help='Preview without indexing')
@click.pass_context
def index_skills(ctx, path, dry_run):
    """Index all skills to Glain for semantic search."""
    skills_dir = Path(path)
    
    if not skills_dir.exists():
        click.echo(f"✗ Skills directory not found: {path}", err=True)
        sys.exit(1)
    
    skill_dirs = [d for d in skills_dir.iterdir() if d.is_dir() and (d / 'SKILL.md').exists()]
    
    click.echo(f"\n{'='*60}")
    click.echo("INDEXING SKILLS TO GLAIN")
    click.echo(f"{'='*60}")
    click.echo(f"Found {len(skill_dirs)} skills\n")
    
    backend = get_glain_backend()
    if backend is None:
        click.echo("✗ Sandstone not installed. Install with: pip install sandstone", err=True)
        sys.exit(1)
    
    success_count = 0
    failed_count = 0
    
    for skill_dir in skill_dirs:
        skill_path = str(skill_dir)
        if dry_run:
            metadata = parse_skill_metadata(skill_path)
            click.echo(f"Would index: {metadata.get('skill_name', skill_dir.name)}")
            success_count += 1
        else:
            result = index_skill_directory(skill_path, backend)
            if result.get('success'):
                click.echo(f"✓ Indexed: {result.get('skill_name')}")
                success_count += 1
            else:
                click.echo(f"✗ Failed: {skill_dir.name} - {result.get('reason')}")
                failed_count += 1
    
    if dry_run:
        click.echo(f"\n[Dry run - would index {success_count} skills]")
    else:
        click.echo(f"\n✅ Successfully indexed {success_count} skills")
        if failed_count > 0:
            click.echo(f"⚠️  Failed to index {failed_count} skills")
    
    click.echo(f"{'='*60}\n")


@cli.group()
def sandstone():
    """Sandstone integration commands."""
    pass


@sandstone.command('search')
@click.argument('query')
@click.option('--limit', '-l', type=int, default=10, help='Maximum results to return')
@click.option('--format', '-f', type=click.Choice(['text', 'json']), default='text', help='Output format')
@click.pass_context
def sandstone_search(ctx, query, limit, format):
    """Search skills semantically using Sandstone/Glain."""
    import asyncio
    import json
    
    backend = get_glain_backend()
    if backend is None:
        click.echo("✗ Sandstone not installed. Install with: pip install sandstone", err=True)
        sys.exit(1)
    
    async def _search():
        await backend.initialize()
        skills = await backend.search_skills(query, limit=limit)
        results = {
            "skills": [
                {
                    "id": s.id,
                    "name": s.name,
                    "description": s.description,
                    "capability": s.capability,
                    "version": s.version,
                }
                for s in skills
            ]
        }
        await backend.close()
        return results
    
    results = asyncio.run(_search())
    
    if format == 'json':
        click.echo(json.dumps(results, indent=2))
    else:
        click.echo(f"\n{'='*60}")
        click.echo(f"SEMANTIC SKILL SEARCH RESULTS: '{query}'")
        click.echo(f"{'='*60}")
        
        skills = results.get("skills", [])
        if skills:
            click.echo(f"\nFound {len(skills)} skills:\n")
            for skill in skills:
                click.echo(f"🔧 [{skill.get('id', 'unknown')}] {skill.get('name', 'No name')}")
                if skill.get('capability'):
                    cap = skill['capability'][:100] + "..." if len(skill['capability']) > 100 else skill['capability']
                    click.echo(f"   {cap}")
                if skill.get('version'):
                    click.echo(f"   📦 Version: {skill['version']}")
                click.echo()
        else:
            click.echo("No skills found.")
        
        click.echo(f"{'='*60}\n")


@sandstone.command('list')
@click.option('--available-only', is_flag=True, help='List only available skills')
@click.option('--format', '-f', type=click.Choice(['text', 'json']), default='text', help='Output format')
@click.pass_context
def sandstone_list(ctx, available_only, format):
    """List skills from Glain."""
    import asyncio
    import json
    
    backend = get_glain_backend()
    if backend is None:
        click.echo("✗ Sandstone not installed. Install with: pip install sandstone", err=True)
        sys.exit(1)
    
    async def _list():
        await backend.initialize()
        skills = await backend.list_skills()
        results = {
            "skills": [
                {
                    "id": s.id,
                    "name": s.name,
                    "description": s.description,
                    "capability": s.capability,
                    "version": s.version,
                    "available": s.metadata.get('available', True),
                    "path": s.metadata.get('skill_path', ''),
                }
                for s in skills
                if not available_only or s.metadata.get('available', True)
            ]
        await backend.close()
        return results
    
    results = asyncio.run(_list())
    
    if format == 'json':
        click.echo(json.dumps(results, indent=2))
    else:
        click.echo(f"\n{'='*60}")
        click.echo("SKILLS FROM GLAIN")
        if available_only:
            click.echo("Filter: available=True")
        click.echo(f"{'='*60}")
        
        skills = results.get("skills", [])
        if skills:
            click.echo(f"\nFound {len(skills)} skills:\n")
            for skill in skills:
                available = "✅" if skill.get('available') else "❌"
                click.echo(f"{available} [{skill.get('id', 'unknown')}] {skill.get('name', 'No name')}")
                if skill.get('path'):
                    click.echo(f"   📁 {skill['path']}")
                if skill.get('version'):
                    click.echo(f"   📦 Version: {skill['version']}")
                click.echo()
        else:
            click.echo("No skills found.")
        
        click.echo(f"{'='*60}\n")


if __name__ == '__main__':
    cli()
