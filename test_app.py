from app import app

# 测试Flask应用是否能够正常启动
with app.test_client() as client:
    # 测试首页
    response = client.get('/')
    print(f'Home page status code: {response.status_code}')
    print(f'Home page content: {response.data[:200]}...')
    
    # 测试搜索功能
    response = client.get('/search?keyword=test')
    print(f'Search page status code: {response.status_code}')
    print(f'Search page content: {response.data[:200]}...')
    
    # 测试创作者中心
    # 需要先登录，否则会重定向到登录页面
    response = client.get('/content_management')
    print(f'Content management page status code: {response.status_code}')
    print(f'Content management page content: {response.data[:200]}...')
    
    print('Flask app test completed successfully!')