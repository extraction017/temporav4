"""Template management routes for event templates."""

from flask import Blueprint, request, jsonify
from datetime import datetime

template_bp = Blueprint('templates', __name__)

@template_bp.route('/templates', methods=['OPTIONS'])
def templates_options():
    """Handle OPTIONS preflight request for /templates"""
    response = jsonify({'status': 'ok'})
    response.headers['Access-Control-Allow-Origin'] = request.headers.get('Origin', 'http://localhost:5173')
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response, 200

@template_bp.route('/templates/<int:template_id>', methods=['OPTIONS'])
def template_by_id_options(template_id):
    """Handle OPTIONS preflight request for /templates/<id>"""
    response = jsonify({'status': 'ok'})
    response.headers['Access-Control-Allow-Origin'] = request.headers.get('Origin', 'http://localhost:5173')
    response.headers['Access-Control-Allow-Methods'] = 'PUT, DELETE, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response, 200

@template_bp.route('/templates/<int:template_id>/use', methods=['OPTIONS'])
def template_use_options(template_id):
    """Handle OPTIONS preflight request for /templates/<id>/use"""
    response = jsonify({'status': 'ok'})
    response.headers['Access-Control-Allow-Origin'] = request.headers.get('Origin', 'http://localhost:5173')
    response.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response, 200

@template_bp.route('/templates/suggest', methods=['OPTIONS'])
def template_suggest_options():
    """Handle OPTIONS preflight request for /templates/suggest"""
    response = jsonify({'status': 'ok'})
    response.headers['Access-Control-Allow-Origin'] = request.headers.get('Origin', 'http://localhost:5173')
    response.headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    return response, 200

@template_bp.route('/templates', methods=['GET'])
def get_templates():
    """Get all event templates."""
    from database import DatabaseManager
    
    db = DatabaseManager()
    
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 
                    id, name, description, title, priority, category,
                    duration, notes, use_count, last_used, created_at
                FROM event_templates
                ORDER BY use_count DESC, name ASC
            """)
            
            templates = []
            for row in cursor.fetchall():
                templates.append({
                    'id': row[0],
                    'name': row[1],
                    'description': row[2],
                    'title': row[3],
                    'priority': row[4],
                    'category': row[5],
                    'duration': row[6],
                    'notes': row[7],
                    'use_count': row[8],
                    'last_used': row[9],
                    'created_at': row[10]
                })
            
            return jsonify({'templates': templates})
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@template_bp.route('/templates', methods=['POST'])
def create_template():
    """Create a new event template."""
    from database import DatabaseManager
    
    data = request.json
    
    # Validate required fields
    required = ['name', 'title', 'priority', 'category', 'duration']
    for field in required:
        if field not in data:
            return jsonify({'error': f'Missing required field: {field}'}), 400
    
    db = DatabaseManager()
    
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO event_templates 
                (name, description, title, priority, category, duration, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                data['name'],
                data.get('description', ''),
                data['title'],
                data['priority'],
                data['category'],
                data['duration'],
                data.get('notes', '')
            ))
            
            template_id = cursor.lastrowid
            
            return jsonify({
                'success': True,
                'template_id': template_id,
                'message': 'Template created successfully'
            })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@template_bp.route('/templates/<int:template_id>', methods=['PUT'])
def update_template(template_id):
    """Update an existing template."""
    from database import DatabaseManager
    
    data = request.json
    db = DatabaseManager()
    
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Build update query dynamically based on provided fields
            update_fields = []
            values = []
            
            allowed_fields = ['name', 'description', 'title', 'priority', 'category', 'duration', 'notes']
            for field in allowed_fields:
                if field in data:
                    update_fields.append(f"{field} = ?")
                    values.append(data[field])
            
            if not update_fields:
                return jsonify({'error': 'No fields to update'}), 400
            
            # Add updated_at timestamp
            update_fields.append("updated_at = ?")
            values.append(datetime.now().isoformat())
            
            # Add template_id to values for WHERE clause
            values.append(template_id)
            
            query = f"""
                UPDATE event_templates 
                SET {', '.join(update_fields)}
                WHERE id = ?
            """
            
            cursor.execute(query, values)
            
            if cursor.rowcount == 0:
                return jsonify({'error': 'Template not found'}), 404
            
            return jsonify({
                'success': True,
                'message': 'Template updated successfully'
            })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@template_bp.route('/templates/<int:template_id>', methods=['DELETE'])
def delete_template(template_id):
    """Delete a template."""
    from database import DatabaseManager
    
    db = DatabaseManager()
    
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM event_templates WHERE id = ?", (template_id,))
            
            if cursor.rowcount == 0:
                return jsonify({'error': 'Template not found'}), 404
            
            return jsonify({
                'success': True,
                'message': 'Template deleted successfully'
            })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@template_bp.route('/templates/<int:template_id>/use', methods=['POST'])
def use_template(template_id):
    """Increment usage count when template is used."""
    from database import DatabaseManager
    
    db = DatabaseManager()
    
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE event_templates 
                SET use_count = use_count + 1,
                    last_used = ?
                WHERE id = ?
            """, (datetime.now().isoformat(), template_id))
            
            if cursor.rowcount == 0:
                return jsonify({'error': 'Template not found'}), 404
            
            return jsonify({
                'success': True,
                'message': 'Template usage recorded'
            })
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@template_bp.route('/templates/suggest', methods=['GET'])
def suggest_templates():
    """Get template suggestions based on search query."""
    query = request.args.get('q', '').lower()
    
    if not query or len(query) < 2:
        return jsonify({'suggestions': []})
    
    from database import DatabaseManager
    
    db = DatabaseManager()
    
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            # Search in template name and title
            cursor.execute("""
                SELECT 
                    id, name, title, category, duration, use_count
                FROM event_templates
                WHERE LOWER(name) LIKE ? OR LOWER(title) LIKE ?
                ORDER BY use_count DESC
                LIMIT 5
            """, (f'%{query}%', f'%{query}%'))
            
            suggestions = []
            for row in cursor.fetchall():
                suggestions.append({
                    'id': row[0],
                    'name': row[1],
                    'title': row[2],
                    'category': row[3],
                    'duration': row[4],
                    'use_count': row[5]
                })
            
            return jsonify({'suggestions': suggestions})
    
    except Exception as e:
        return jsonify({'error': str(e)}), 500
