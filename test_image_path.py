from flask import Flask, url_for
import os

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'static/avatars'

with app.test_request_context():
    # 测试图片路径生成
    image_filename = '1_1773816471.203074_2026-03-18_224345.png'
    static_url = url_for('static', filename='avatars/' + image_filename)
    print(f'Static URL for image: {static_url}')
    
    # 测试文件是否存在
    file_path = os.path.join(app.config['UPLOAD_FOLDER'], image_filename)
    print(f'File exists: {os.path.exists(file_path)}')
    print(f'File path: {file_path}')